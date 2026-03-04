# OpenRTI Simulation Environment

## OpenRTI 编译安装

### 0. 系统环境
```bash
cat /etc/os-release
PRETTY_NAME="Ubuntu 24.04.3 LTS"
NAME="Ubuntu"
VERSION_ID="24.04"
VERSION="24.04.3 LTS (Noble Numbat)"
```

### 1. 安装依赖库

Ubuntu 24.04 默认对应的 Python 版本为 **3.12.3**

```bash
apt-get update && apt-get install -y sudo build-essential cmake git zlib1g-dev python3 python3-dev python3-pip net-tools
```

### 2. 克隆 OpenRTI 发行版

```bash
git clone --depth 1 --branch release-0.10 git://git.code.sf.net/p/openrti/OpenRTI openrti-OpenRTI
```

### 3. 编译与安装

```bash
cd openrti-OpenRTI/
mkdir build && cd build
cmake -DCMAKE_INSTALL_PREFIX=/usr/local ..
make -j$(nproc)
sudo make install
```

### 4. 测试验证

#### 4.1 基础测试

```bash
make test
```

全部通过:

```bash
100% tests passed, 0 tests failed out of 150
```

#### 4.2 服务端测试

```bash
rtinode
```

启动另一个终端：

```bash
netstat -tulpn | grep 14321
```

rtinode 使用 14321 端口:

```text
tcp        0      0 0.0.0.0:14321           0.0.0.0:* LISTEN      5112/rtinode
tcp6       0      0 :::14321                :::* LISTEN      5112/rtinode
```

#### 4.3 Python 绑定测试

执行以下测试命令:

```bash
python3 -c "import rti1516e; print('Python 1516e 模块加载成功！')"
```

**报错处理：**

* **报错 `ModuleNotFoundError`**:
执行以下命令添加路径:
```bash
export PYTHONPATH=/usr/local/lib/python3.12/site-packages:$PYTHONPATH
```

* **报错 `ImportError` (undefined symbol)**:
这是由于符号链接加载问题，执行:
```bash
export LD_PRELOAD=/usr/local/lib/libfedtime1516e.so
```


**永久配置环境变量：**

* **将配置写入 `~/.bashrc`**:

```bash
echo 'export PYTHONPATH=/usr/local/lib/python3.12/site-packages:$PYTHONPATH' >> ~/.bashrc
echo 'export LD_PRELOAD=/usr/local/lib/libfedtime1516e.so' >> ~/.bashrc
source ~/.bashrc
```