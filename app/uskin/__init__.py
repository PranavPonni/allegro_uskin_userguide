"""Backend of the Allegro Hand + uSkin + Manus control GUI.

Pure standard library + PyYAML + numpy (OpenCV and pynput are optional).
ROS is never imported in this process: everything ROS related runs in child
processes with a clean, explicitly sourced environment (see ``units.py``).
"""

__version__ = "3.3.0"
