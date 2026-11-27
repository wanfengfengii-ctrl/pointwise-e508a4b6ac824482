# 社区浮雕印房试压服务

带课员按纸幅核出版样定额。学员领取定额票，印务员凭原票记实压。值班员把甲台自由额度移给乙台，最后按试压事实交班。

## 运行

需要 Python 3.11 标准库。在仓库根目录运行完整回归和固定班次示例。

```sh
python3 -B check_project.py
python3 -B demo.py
```

`check_project.py` 也会执行 `swap_cases.py verify` 的三组对调业务核验。对调班次可单独运行：

```sh
python3 -B swap_cases.py baseline
python3 -B swap_cases.py verify
python3 -B swap_cases.py demo
```

也能用三条命令分别启动甲、乙和值班 HTTP 服务。三者均绑定 `127.0.0.1`，使用相同且重开后保持不变的部署密钥。例中的密钥供本地试用。

```sh
python3 -B -m rounds.http A --db alpha.sqlite --port 8101 --key local-press-example-key-0123456789
python3 -B -m rounds.http B --db beta.sqlite --port 8102 --key local-press-example-key-0123456789
python3 -B -m rounds.http review --a-db alpha.sqlite --b-db beta.sqlite --port 8103 --key local-press-example-key-0123456789
```

数据库应放在同一台机器的磁盘上，服务以 SQLite 删除式回滚日志运行。初始化补建结构并校验库的所属台，重复执行仍保留已有轮次和业务记录。移交凭据由调用方从甲台带给乙台，可以延后投递。乙台实收只访问自己的数据库。值班服务在读取或封存时关联两份库。

## HTTP 接口

表中操作均以 `POST /<操作>` 接收 JSON 对象。成功返回 `{"result": ...}`。轮次和各类单号为非空文本，台号为 `A` 或 `B`。长度单位为毫米，纸量单位为张，目标单位为件，均用 JSON 整数。

| 操作 | 服务 | 请求字段 | 结果 |
| --- | --- | --- | --- |
| `open` | 指定台 | `round_id`, `station`, `initial_sheets` | 原始登记。同初值复领，异初值冲突。 |
| `proof` | 任一台 | `round_id`, `stock`, `plate`, `gap`, `target` | `proof_id`、每张件数 `per_sheet`、网格方向和张数 `sheets`。 |
| `issue` | 指定台 | `round_id`, `station`, `proof_id`, `request_id` | 原票及签发台、版样和固定张数。 |
| `redeem` | 签发台 | `round_id`, `station`, `ticket_id`, `request_id` | `impression` 和 `receipt`。按首次请求号复领，或由原票号查首执。 |
| `swap` | 甲台或乙台 | `round_id`, `swap_id`, `tickets`，续办时可带 `evidence` | 本台 `status` 和可转交的非空 `evidence`；完整交接规则见 `SWAP.md`。 |
| `dispatch` | 甲台 | `round_id`, `source`, `destination`, `handoff_id`, `sheets` | 正式 `manifest`。方向为 `A` 到 `B`。 |
| `receive` | 乙台 | `round_id`, `station`, `manifest` | 实收 `receipt`。应原样递交出件返回的 `manifest`。 |
| `close` | 值班 | `round_id`, `close_id` | `pending` 进度或 `sealed` 清单。清单按原结算号复领。 |
| `lookup` | 台端或值班 | `round_id`, `kind`, `id`，部分查询需 `station` | 当前业务记录或原结果。 |

`stock` 带 `width`, `height`, `left`, `right`, `top`, `bottom`。`plate` 带 `plate_id`, `width`, `height`。纸幅、版样边长及目标必须为正数，留边和间距可以为零。每轴用 `(净长+间距)//(版边+间距)`，同行首末件与纸边之间无需额外间距。取原向和整版转向中件数较多者，并列选转向。净印区为空或两方向均放不下时无有效校样。校样号携带验证过的轮次及输入，可在另一台同轮核验。票保存校样和版样快照。

查询种类及 `id` 的含义如下。台端本地查询默认本台，值班入口的本地记录查询须指定 `station`。

- `ticket` 使用票号，返回票面和已领或已兑状态。
- `impression` 使用印次号，返回实压记录。
- `receipt` 使用原票号，返回实际印次和首执。已领未兑返回 `pending`。
- `press_request` 使用兑票请求号，读取已提交的结果。
- `balance` 使用当前 `round_id` 作为 `id`，返回本台纸量分项。
- `handoff` 在值班端使用移交号，返回 `in_transit` 或 `received`。
- `closeout` 在值班端使用结算号，返回原清单或已知关轮请求的进度状态。

错误响应为 `{"error":{"code":...,"message":...}}`。输入格式错误为 400，未知记录为 404。额度不足 `INSUFFICIENT`、参数冲突 `CONFLICT`、错台 `WRONG_STATION`、错轮 `WRONG_ROUND`、对调待核 `SWAP_PENDING` 或封存 `SEALED` 为 409。不可校样 `NO_FIT`、无效校样 `INVALID_PROOF`、无效移交凭据 `INVALID_MANIFEST`、无效对调凭据 `INVALID_SWAP_EVIDENCE` 为 422。库不可用时返回 503 `UNAVAILABLE`。额度拒绝和输入拒绝均无业务写入。

## 固定班次与账务

甲初值 5 张，乙初值 0 张。净幅 70×40，间距 0。A 版 15×30，目标 5 件，需 2 张。B 版 16×25，目标 4 件，需 1 张。甲先兑 B，再保留 A 票所需的 2 张，只能转出剩余 2 张。甲台断联时乙台可凭原件实收并压印 2 张。甲恢复后兑原 A 票。交班清单记甲 3 张、乙 2 张，A 版 4 张、B 版 1 张，两台余量为 0。

可签量等于初值加本台实收，减转出、实压和未兑承诺。兑结时挂票转成等量的实压。出纸号从 1 起，按台和轮次连续编号。转出在对方正式实收前列在途。两台保有可签量、挂票量、实际印量及在途量之和等于初始总量。只有双方账目核齐且没有挂票和在途时，才封存并保存清单。允许带未使用的余量交班。
