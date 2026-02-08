import rti1516e
import inspect

module = rti1516e
filename = "rti1516e.pyi"

with open(filename, "w") as f:
    f.write("from typing import Any, List, Dict, Set, Optional\n\n")
    
    for name in dir(module):
        if name.startswith("__"): continue
        
        obj = getattr(module, name)
        
        if inspect.isclass(obj):
            # 识别类
            base = "Exception" if "Error" in name or "Exception" in name else "object"
            f.write(f"class {name}:\n")
            # 尝试获取类的方法
            methods = [m for m in dir(obj) if not m.startswith("__")]
            if not methods:
                f.write("    ...\n")
            for m in methods:
                f.write(f"    def {m}(self, *args, **kwargs) -> Any: ...\n")
            f.write("\n")
            
        elif inspect.isroutine(obj):
            # 识别函数
            f.write(f"def {name}(*args, **kwargs) -> Any: ...\n\n")
            
        else:
            # 识别常量
            f.write(f"{name}: {type(obj).__name__}\n")

print(f"成功生成 {filename}，请将其移动到 .so 文件同级目录下。")