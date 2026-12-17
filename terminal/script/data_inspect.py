import pickle
import numpy as np

# Set your file path (update to your actual episode folder and file)
file_path = "../../data/my_first_task/episode0/timestep20.pkl"
# [allegro_uskin_userguide] added: the pickle file can also be given on the command line,
#   python3 data_inspect.py ~/allegro_uskin_userguide/data/my_first_task/episode0/timestep20.pkl
import os as _os
import sys as _sys
if len(_sys.argv) > 1:
    file_path = _os.path.expanduser(_sys.argv[1])

# Load the pickle file
with open(file_path, "rb") as f:
    data = pickle.load(f)

print("== Tactile values after offset subtraction ==")
for key in data:
    if 'tactile' in key:
        arr = np.array(data[key])
        print(f"{key}: mean = {np.mean(arr):.2f}, max = {np.max(arr):.2f}, min = {np.min(arr):.2f}")
