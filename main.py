import time
import os
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import datetime
import re


def extract_ml_features(file_path):
        features = {
            "JobID": 407305,
            "SubmitTime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "RequestedTime": 0,
            "AllocatedProcessors": 0,
            "RequestedProcessors": 0,
            "RequestedMemory": 0
        }

        with open(file_path, 'r') as f:
            content = f.read()

        # 1. Extract Processors (from nodes=X:ppn=Y)
        # Formula: nodes * ppn
        proc_match = re.search(r'nodes=(\d+):ppn=(\d+)', content)
        if proc_match:
            nodes = int(proc_match.group(1))
            ppn = int(proc_match.group(2))
            total_procs = nodes * ppn
            features["RequestedProcessors"] = total_procs
            features["AllocatedProcessors"] = total_procs # Initially same as requested

        # 2. Extract Memory (e.g., 64gb)
        mem_match = re.search(r'mem=(\d+)([a-zA-Z]+)', content)
        if mem_match:
            val = int(mem_match.group(1))
            unit = mem_match.group(2).lower()
            # Convert to MB or GB as per your model's training
            features["RequestedMemory"] = val if "gb" in unit else val / 1024

        # 3. Extract Requested Time (Walltime 01:00:00 -> converted to minutes)
        time_match = re.search(r'walltime=(\d+):(\d+):(\d+)', content)
        if time_match:
            h, m, s = map(int, time_match.groups())
            features["RequestedTime"] = (h * 60) + m + (s / 60)

        # 4. JobID (Extracted from the filename suffix like .o123)
        job_id_match = re.search(r'\d+$', file_path)
        if job_id_match:
            features["JobID"] = job_id_match.group()

        return features


class JobHandler(FileSystemEventHandler):

    def on_created(self, event):
        # We only care about .pbs or output files
        if event.is_directory or not event.src_path.endswith('.pbs'):
            return
        
        print(f"New job file detected: {event.src_path}")
        print(f"Features extracted: {extract_ml_features(event.src_path)}")
        self.analyze_job(event.src_path)

    def analyze_job(self, file_path):
        with open(file_path, 'r') as f:
            content = f.read()
        # --- YOUR ML MODEL LOGIC HERE ---"
        # Example: Mocking a resource check
        print(f"Analyzing resources for: {os.path.basename(file_path)}")
        
        
        # Check for a "requirement" in the file
        if "nodes=100" in content:
            print("ALERT: ML Model predicts this job is requesting TOO MANY resources!")
            print("Action: Blocking submission and alerting user via LPBS.")
        else:
            print("Resources verified. Job is safe to run.")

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