import psutil
import os
try:
    p = psutil.Process(22952)
    print(f"CWD: {p.cwd()}")
except Exception as e:
    print(e)
