# RunningHub CLI Enhanced (`rh`)

基于 [runninghub-cli](https://pypi.org/project/runninghub-cli/) 增强版，新增**工作台工作流**支持和**智能多文件输出**。

## 新增功能

### 1. 工作台工作流 (`rh workflow run`)

原版只支持公开应用市场（`rh app run`），本版新增工作台 workflow 调用：

```bash
# 直接跑工作流
rh workflow run 2078369743677173761

# 带参数
rh workflow run 2078369743677173761 --node "6:prompt=一只赛博朋克猫"

# 传文件
rh workflow run 2078369743677173761 --file "10:image=D:\photo.jpg"
```

### 2. 智能多文件输出

- **默认保存**：不传 `-o` 时，自动保存全部输出到 `~/rh-output/`（Windows: `%USERPROFILE%\rh-output\`），使用原始文件名
- **指定目录**：`-o ./dir/`（末尾带分隔符），全部文件保存到目录，原始文件名
- **指定文件**：`-o result.png`，第一个文件用此名，其余自动加 `_2`、`_3` 后缀
- **视频兼容**：MP4 文件自动修补头部，提升播放器兼容性

```bash
# 全部保存到默认目录
rh workflow run 2078369743677173761

# 指定目录
rh workflow run 2078369743677173761 -o D:\output\

# 指定文件名（多文件自动 _2, _3）
rh workflow run 2078369743677173761 -o result.png
```

### 3. 双端点支持

通过修改 `rh/client.py` 中的 URL 常量，可在 runninghub.cn 和 runninghub.ai 之间切换。本版默认使用 `.ai`。

## 安装

```bash
pip install -e .
# 或
pip install git+https://github.com/YOUR_USERNAME/runninghub-cli-enhanced.git
```

## 设置

```bash
# Windows PowerShell
$env:RH_API_KEY = "你的RunningHub API Key"

# Linux/macOS
export RH_API_KEY=你的RunningHub_API_Key
```

获取 API Key: https://www.runninghub.ai → 个人中心 → API 控制台

## 命令参考

| 命令 | 用途 |
|------|------|
| `rh account status` | 查询账户余额 |
| `rh model auto --task text-to-image --prompt "..."` | 内置模型出图 |
| `rh model list --type image` | 列出可用模型 |
| `rh app list --search "关键词"` | 搜索公开应用 |
| `rh app run <webappId>` | 运行公开应用 |
| **`rh workflow run <workflowId>`** | **运行工作台工作流** |
| `rh task status <taskId>` | 查询任务状态 |

## License

MIT
