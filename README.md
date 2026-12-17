# mosaic-text

[![Tests](https://github.com/smartzhanghb/mosaic-text/actions/workflows/test.yml/badge.svg)](https://github.com/smartzhanghb/mosaic-text/actions/workflows/test.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

从口令红包截图底部的红色方格中，推测被马赛克覆盖的文字。支持一张或多张图片，保留繁简、异体字、数字和英文大小写。可以作为 Agent Skill 使用，也可以直接运行 Python 脚本。

**适用范围**　当前版本针对 macOS 上的红底白字、等距排列的口令红包截图。请保留完整字格和四周空白，尽量使用未经缩放、压缩的原始 PNG。像素化会丢失信息，不同文字可能产生相似色块。纯色遮挡和照片不在识别范围内。

## 在 macOS 安装

准备 Git、Python 3.9 或更高版本，并确认系统有苹方简体常规体（PingFang SC Regular）和 Times New Roman。仓库不分发字体。

下面的命令将 Skill 装入 Codex 的用户技能目录，Python 依赖放到独立虚拟环境。若该目录已有同名 Skill，请先核对已有版本。

```bash
mkdir -p "$HOME/.agents/skills" "$HOME/.local/share/mosaic-text"
git clone https://github.com/smartzhanghb/mosaic-text.git "$HOME/.agents/skills/mosaic-text"
cd "$HOME/.agents/skills/mosaic-text"
python3 -m venv "$HOME/.local/share/mosaic-text/venv"
source "$HOME/.local/share/mosaic-text/venv/bin/activate"
python -m pip install -r requirements.txt
python scripts/read_mosaic.py --help
```

新开一个会话，附上截图。若客户端没有自动选择 Skill，可以输入以下提示。

> 用 $mosaic-text 按顺序识别这些截图。每条口令单独给一个可复制的代码块，标出存疑的字。

其他支持 `SKILL.md` 的客户端可将仓库根目录放入自己的技能目录。仅使用命令行时可将仓库克隆到任意位置。

## 命令行

在仓库根目录、已激活虚拟环境的终端中运行。下列文件名和候选文字仅作演示。

```bash
# 直接显示文字和存疑位置
python scripts/read_mosaic.py "截图.png"

# 输入多张图，按原顺序返回 JSON 数组
python scripts/read_mosaic.py --json "图一.png" "图二.png"

# 逐字检验一个与字格数相同的猜测，保留独立识别结果
python scripts/read_mosaic.py --json --compare '春风又绿江南岸' "七格截图.png"
```

| 字段 | 含义 |
| --- | --- |
| `rows` | 每行检测出的字格数，可与原图核对 |
| `text` | 拼接后的首选文字，证据不足时用 `□` 占位 |
| `cells[].position` | 从 1 开始的字符位置 |
| `cells[].uncertain` | 是否建议人工复核 |
| `cells[].candidates` | 最多四个候选，拟合误差 `error` 越小越好，分值并非概率 |
| `cells[].comparison` | 使用 `--compare` 时给出的猜测字及误差，超出字库时为 `null` |

一张图处理失败时，该项会返回顶层 `error`，程序继续处理其余图片。所有图片均处理成功时退出码为 0，有失败时为 1。

## 为什么能识别部分文字

马赛克可能保留每个小块的平均亮度。笔画占据的面积不同，留下的亮度分布也不同。脚本先估计方格位置和像素块间距，再用本地字体模拟每个候选字落入各块的笔画面积。粗筛后微调字号和位置，用同一行的基线约束候选排序。

例如，数字 `1` 和小写字母 `l` 有时很难区分。遇到相近候选，应结合原图、相邻字符和其他截图核对。不要随意把看起来奇怪的字改成常用字。

## 测试和隐私

```bash
python -m unittest discover -s tests -v
```

自动测试用合成方格检查网格定位、行列提取和批量错误处理。完整识别依赖 macOS 字体，需在本机另行验证。

识别脚本在本地计算，不发起网络请求。请只处理有权查看的内容。若使用 Agent，附件如何传输取决于所用客户端。JSON 包含输入路径和识别文字，提交问题前请移除敏感信息。

[MIT 许可证](LICENSE)
