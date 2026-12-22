<h1 align="center">ClaimCV</h1>
<p align="center"><b>求职信里的每句话，都拿得出凭据。</b></p>
<p align="center"><a href="README.md">English</a> · 简体中文</p>

![ClaimCV 中的一封求职信：数字写错的句子被标出，一条线把它连到与之矛盾的事实。](docs/screenshot-zh.png)

AI 几秒钟就能写出一封不错的求职信，然后在第三段说你把成本降低了 45%。其实是 38%。
ClaimCV 把求职信和简历里的每句话，与你自己写下的事实逐条核对，并显示每句话背后的那条事实。

```
$ claimcv --lang zh check letter.md --evidence profile.yaml

x  我把 PostgreSQL 存储成本降低了 45%。  [tidewatch.2]
     - 证据里没有 45%
```

## 试用

```
pipx install claimcv
claimcv serve --demo
```

打开后是一位虚构的求职者和三个职位。需要 Python 3.10 或更高版本，不需要账号、密钥或模型。

## 功能

- **用规则核对，不用另一个模型来判断。** 覆盖数字、单位、技能、雇主、职责、工作年限、方向写反（「从 40 秒到 9 分钟」），以及把两段经历的成果拼在一起。
- **对照职位要求与你的证据**，不值得花一晚上的职位会直接告诉你。
- **离线写出初稿**，内容来自你自己的事实，中英文都可以。想要更好的文笔可以接入模型；模型的草稿走同一套核对，不合格就退回重写，最多三轮。
- **读取公开招聘页**：Greenhouse、Lever、Ashby，只留下匹配的职位。
- **导出** Word、HTML 和 Markdown。草稿里有被拦下的说法时，必须明确选择仍要导出，并留下记录。

它不会替你投递。

## 准确率

| 测试集 | 查出没有依据的句子 | 误伤有依据的句子 |
|---|---|---|
| 开发集（编写规则时使用） | 30 句中 30 句 | 20 句中 0 句 |
| 保留集（换了人物和职业） | 30 句中 25 句 | 20 句中 0 句 |

「查出」指拦下或标为待确认。规则只用开发集调整。两个测试集都不大，而且由作者自己编写，所以请把这些数字当作回归测试，而不是承诺。漏掉的是数字和名称都没错、但意思变了的句子。**「已核实」的意思是「与你的证据没有矛盾」，不等于「真实」。** 可以自己运行：`python evals/run.py`。

发现判断有误，请[提交问题](../../issues/new?template=wrong_verdict.yml)，每一条都会变成测试。

## 接入模型（可选）

支持任何兼容 OpenAI 接口的服务，包括本地模型：

```
CLAIMCV_LLM_BASE_URL=http://localhost:11434/v1
CLAIMCV_LLM_MODEL=qwen3
CLAIMCV_LLM_API_KEY=            # 只有在线服务需要
```

姓名、邮箱和电话不会发给模型；你的事实和招聘信息会。

## 隐私与安全

数据保存在 `~/.claimcv` 的一个 SQLite 文件里，没有任何统计上报。服务只监听本机，拒绝其他网站发来的请求，只会连接三个固定的招聘页域名和你配置的模型。它没有登录功能，请不要放到公网上。详见[威胁模型](docs/THREAT_MODEL.md)。

## 参与

[架构](docs/ARCHITECTURE.zh-CN.md) · [设计决定](docs/DECISIONS.md) · [贡献指南](CONTRIBUTING.md) · [MIT 许可证](LICENSE)
