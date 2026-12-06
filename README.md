# 古籍数字化修复管理平台

图书馆登记古籍、管理修复工序与扫描批次，追踪每册从入库到数字化的全流程。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 古籍登记 | `book` | 古籍 | 书名、著者、版本年代 |
| 修复工序 | `restore` | 修复单 | 古籍编号、损坏描述、修复方案 |
| 纸页检测 | `paper_test` | 检测记录 | 古籍编号、页号、纤维成分 |
| 扫描批次 | `scan_batch` | 扫描批 | 古籍编号、扫描页数、分辨率 |
| 版本比对 | `version_diff` | 比对记录 | 古籍编号、对照版本、异文条数 |
| 库房管理 | `storage` | 库房位置 | 库房编号、架号、层号 |
| 调阅记录 | `lend` | 调阅单 | 古籍编号、调阅人、调阅目的 |
| 专家鉴定 | `expert` | 鉴定单 | 古籍编号、鉴定领域、指派专家 |
| 损坏报告 | `damage` | 损坏记录 | 古籍编号、损坏类型、发现日期 |
| 数字发布 | `publish` | 数字版本 | 古籍编号、文件大小、开放范围 |
| 编目扩展 | `catalog` | 编目条目 | 古籍编号、分类号、主题词 |
| 读者反馈 | `feedback` | 反馈记录 | 古籍编号、反馈内容、反馈人 |
| 经费项目 | `grant` | 项目档案 | 项目名称、经费来源、金额 |
| 展览策划 | `exhibit` | 展览活动 | 展览主题、展品数量、开展日期 |
| 保险登记 | `insurance` | 保险单 | 古籍编号、保险公司、保额 |
| 释读记录 | `transcript` | 释读稿 | 古籍编号、底稿编号、异文标识、原文段落、释读结果 |
| 温湿度监控 | `temp_monitor` | 环境数据 | 库房编号、记录时间、温度 |
| 缩微拍摄 | `microfilm` | 缩微胶卷 | 古籍编号、胶卷编号、拍摄帧数 |
| 装帧修复 | `bind_repair` | 装帧记录 | 古籍编号、装帧类型、修复材料 |
| 应急方案 | `emergency` | 应急记录 | 方案名称、适用场景、演练日期 |

## 异文审校底稿（版本比对 → 释读记录）

版本比对在"异文条数、校勘结论"之外，支持逐条异文的审校交收：

1. **异文明细**：比对记录下登记/更正逐条异文（页号、异文标识、底本原文、对照原文），
   古籍编号与对照版本以比对记录为准，另一册同位置异文不会混入。
2. **签发底稿**：校勘员在比对记录上签发"异文审校回填单"（底稿编号 `RS-记录-序号`），
   每条异文做内容快照并计算内容指纹（绑定古籍+对照版本+页号+标识+原文）。
   签发后异文再更正，底稿快照不变，历史内容始终可查回。
3. **回传**：释读人下载回填单 CSV，按异文标识填写意见与结论（采纳/存疑/否决）后上传；
   同一 `request_id` 重试按原申请返回，不重复写入。
4. **确认**：逐条校验意见基于指纹与当前异文指纹——一致的有效项先确认回收并生成
   已确认释读稿（关联底稿编号+异文标识，最多写入一次）；异文已更正的条目
   不静默套用旧意见，标记冲突并形成补审事项（原意见、原快照、当前内容留痕）。
5. **补审**：补审意见针对更正后内容提交，之后可再次确认；底稿详情逐条给出
   "可确认/需补审"提示，释读员可判断先确认有效项还是等补审后一起确认。

相关接口（前缀 `/api`）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET/POST | `/version_diff/{id}/variants` | 异文列表 / 登记异文 |
| PUT | `/version_diff/{id}/variants/{vid}` | 更正异文（不影响已签发快照） |
| POST/GET | `/version_diff/{id}/review_sheets` | 签发底稿 / 底稿列表 |
| GET | `/review_sheets/{no}` | 底稿详情（快照、当前内容、逐条可确认性） |
| GET | `/review_sheets/{no}/download` | 下载回填单 CSV |
| POST/GET | `/review_sheets/{no}/returns` | 上传回传（幂等）/ 回传记录 |
| POST | `/review_sheets/{no}/confirm` | 确认回传意见（可传`仅确认`做部分确认） |
| GET | `/review_sheets/{no}/followups` | 补审事项 |
| POST | `/review_sheets/{no}/followups/{fid}/resolve` | 提交补审 |

内部支撑表（`diff_variant`、`review_sheet`、`review_return`、`review_followup`）
不计入业务模块清单与运营概览。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
