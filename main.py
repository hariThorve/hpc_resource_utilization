import time
import os
import csv
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import datetime
import re
import pickle
from functools import lru_cache

import numpy as np


FEATURE_ORDER = [
    "JobID",
    "SubmitTime",
    "RequestedTime",
    "AllocatedProcessors",
    "RequestedProcessors",
    "RequestedMemory",
    "requestedMemory_per_cpu",
]

DATASET_PATH = "filtered_hpc_dataset.csv"
MODEL_PATH = "xgb_model.pkl"


def format_memory_kb(memory_kb):
        memory_kb = float(memory_kb)
        if memory_kb >= 1024 * 1024:
            return f"{memory_kb / (1024 * 1024):.2f} GB ({memory_kb:.0f} KB)"
        if memory_kb >= 1024:
            return f"{memory_kb / 1024:.2f} MB ({memory_kb:.0f} KB)"
        return f"{memory_kb:.0f} KB"


def format_duration(seconds):
        seconds = int(round(float(seconds)))
        hours, remainder = divmod(seconds, 3600)
        minutes, secs = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d} ({seconds} seconds)"


@lru_cache(maxsize=1)
def load_training_artifacts():
        rows = []
        with open(DATASET_PATH, newline='') as csvfile:
            reader = csv.DictReader(csvfile)
            for row in reader:
                rows.append(row)

        if not rows:
            raise ValueError(f"No rows found in {DATASET_PATH}")

        x_rows = []
        y_values = []
        for row in rows:
            x_rows.append([float(row[column]) for column in FEATURE_ORDER])
            y_values.append(float(row["UsedMemory"]))

        x_all = np.array(x_rows, dtype=float)
        y_all = np.array(y_values, dtype=float)

        sample_count = len(x_all)
        test_count = int(np.ceil(sample_count * 0.33))
        rng = np.random.RandomState(42)
        permutation = rng.permutation(sample_count)
        train_indices = permutation[test_count:]

        x_train = x_all[train_indices]
        y_train = y_all[train_indices]

        x_mean = x_train.mean(axis=0)
        x_scale = x_train.std(axis=0)
        x_scale[x_scale == 0] = 1.0

        y_mean = float(y_train.mean())
        y_scale = float(y_train.std())
        if y_scale == 0:
            y_scale = 1.0

        with open(MODEL_PATH, 'rb') as file:
            model = pickle.load(file)

        return model, x_mean, x_scale, y_mean, y_scale


def extract_ml_features(file_path):
        """
        Parses a .pbs file and returns a dictionary mapped to the dataset features:
        JobID, SubmitTime, RequestedTime, AllocatedProcessors, RequestedProcessors, RequestedMemory
        """
        # Initialize with defaults (0 or current timestamp)
        features = {
            "JobID": 0,
            "SubmitTime": int(time.time()), # Local time as proxy for log start
            "RequestedTime": 0,             # Target: Seconds
            "AllocatedProcessors": 0,       # Target: Count
            "RequestedProcessors": 0,       # Target: Count
            "RequestedMemory": 0.0          # Target: Kilobytes (KB)
        }

        with open(file_path, 'r') as f:
            content = f.read()

        # 1. Extract JobID from the filename (e.g., test.pbs.o7019 -> 7019)
        job_id_match = re.search(r'\.[oe](\d+)$', file_path)
        if job_id_match:
            features["JobID"] = int(job_id_match.group(1))

        # 2. Parse Processors (Nodes * PPN)
        # Format: #PBS -l nodes=1:ppn=16
        proc_match = re.search(r'nodes=(\d+):ppn=(\d+)', content)
        if proc_match:
            nodes = int(proc_match.group(1))
            ppn = int(proc_match.group(2))
            total_procs = nodes * ppn
            features["RequestedProcessors"] = total_procs
            features["AllocatedProcessors"] = total_procs

        # 3. Parse RequestedTime (Walltime HH:MM:SS -> Seconds)
        # Format: #PBS -l walltime=12:00:00
        time_match = re.search(r'walltime=(\d+):(\d+):(\d+)', content)
        if time_match:
            h, m, s = map(int, time_match.groups())
            features["RequestedTime"] = (h * 3600) + (m * 60) + s

        # 4. Parse RequestedMemory (Supports kb, mb, gb -> Target: KB)
        # Format: #PBS -l mem=972800kb
        mem_match = re.search(r'mem=(\d+)([a-zA-Z]+)', content)
        if mem_match:
            val = int(mem_match.group(1))
            unit = mem_match.group(2).lower()
            
            if 'gb' in unit:
                features["RequestedMemory"] = val * 1024 * 1024
            elif 'mb' in unit:
                features["RequestedMemory"] = val * 1024
            else: # Assumes kb
                features["RequestedMemory"] = float(val)

        # 5. Calculate per-CPU memory (optional feature from your image)
        if features["RequestedProcessors"] > 0:
            features["requestedMemory_per_cpu"] = features["RequestedMemory"] / features["RequestedProcessors"]

        return features


class JobHandler(FileSystemEventHandler):

    def on_created(self, event):
        # We only care about .pbs or output files
        if event.is_directory or not event.src_path.endswith('.pbs'):
            return

        features = extract_ml_features(event.src_path)
        print(f"New job file detected: {event.src_path}")
        print(f"Features extracted: {features}")
        self.analyze_job(event.src_path, features)

    def analyze_job(self, file_path, features):
        with open(file_path, 'r') as f:
            content = f.read()

        raw_feature_vector = np.array(
            [[features.get(name, 0.0) for name in FEATURE_ORDER]],
            dtype=float,
        )
        model, x_mean, x_scale, y_mean, y_scale = load_training_artifacts()
        scaled_feature_vector = (raw_feature_vector - x_mean) / x_scale
        scaled_prediction = model.predict(scaled_feature_vector)
        predicted_used_memory_kb = float((scaled_prediction[0] * y_scale) + y_mean)

        print(f"Analyzing resources for: {os.path.basename(file_path)}")
        print("Requested resources:")
        print(f"  Time: {format_duration(features['RequestedTime'])}")
        print(f"  Processors: {features['RequestedProcessors']} cores")
        print(f"  Memory: {format_memory_kb(features['RequestedMemory'])}")
        print("Predicted resource usage:")
        print(f"  Memory used: {format_memory_kb(predicted_used_memory_kb)}")
        print("Prediction summary:")
        print(
            f"  Requested memory = {format_memory_kb(features['RequestedMemory'])}, "
            f"predicted memory used = {format_memory_kb(predicted_used_memory_kb)}"
        )
        
        
        # Check for a "requirement" in the file
        # if "nodes=100" in content:
        #     print("ALERT: ML Model predicts this job is requesting TOO MANY resources!")
        #     print("Action: Blocking submission and alerting user via LPBS.")
        # else:
        #     print("Resources verified. Job is safe to run.")

if __name__ == "__main__":
    path = "."  # Monitor the current directory
    event_handler = JobHandler()
    observer = Observer()
    observer.schedule(event_handler, path, recursive=False)
    observer.start()
    print("Monitoring for new job files... (Press Ctrl+C to stop)")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
