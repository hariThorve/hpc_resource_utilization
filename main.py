import time
import os
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

class JobHandler(FileSystemEventHandler):
    def on_created(self, event):
        # We only care about .pbs or output files
        if event.is_directory or not event.src_path.endswith('.pbs'):
            return
        
        print(f"New job file detected: {event.src_path}")
        self.analyze_job(event.src_path)

    def analyze_job(self, file_path):
        with open(file_path, 'r') as f:
            content = f.read()
            
        # --- YOUR ML MODEL LOGIC HERE ---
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
