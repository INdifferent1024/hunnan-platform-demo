# 浑南区校企融合优质服务区域平台 · 演示部署包

本仓库把原项目的**前端静态原型**和 **FastAPI 后端**合并成一个可直接运行、可直接部署的演示包。

## 1. 项目组成

| 目录 | 来源 | 说明 |
| --- | --- | --- |
| `app/` | 原 `hunnan-platform/app` | FastAPI 后端：认证、编码、需求/能力池、派送引擎、对接、项目中心、检索、统计 |
| `static/` | 原 `web/` | 前端静态页面（HTML + CSS + 图片），新增 `config.js` 与 `api-bridge.js` |
| `scripts/`、`tests/` | 原后端 | 数据库初始化与接口测试 |
| `data/platform.db` | 原后端 | 自带演示数据的 SQLite 数据库；首次启动会自动建表并灌种子 |

### 前后端是怎么连上的

原 `web/` 是纯 `localStorage` 原型，不发任何网络请求。本包增加了 `static/api-bridge.js`：

1. 页面加载时请求 `GET /api/v1/projects?type=all&page_size=30&sort=recommend`；
2. 成功后，用数据库里的真实需求/成果卡片替换首页轮播和项目中心的静态卡片；
3. 同时暴露 `window.HunnanAPI`，提供 `login / me / getStats / getProjects / request`，供后续页面继续接入；
4. 后端不可达时**静默回退**到原原型内容，页面不会白屏。

后端地址配置见 `static/config.js`。同源部署时留空即可；若前端单独放到 Cloudflare Pages，把 `window.HUNNAN_API_BASE` 改成后端根地址。

## 2. 本地运行

```bash
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

打开 http://127.0.0.1:8000 访问前端，http://127.0.0.1:8000/docs 查看接口文档，http://127.0.0.1:8000/health 查看健康状态。

演示账号（种子数据）：

| 角色 | 手机号 | 密码 |
| --- | --- | --- |
| 管理员 | 13800000000 | Admin@123456 |
| 企业 | 13900000001 | Demo@123456 |
| 团队 | 13900000011 | Demo@123456 |

> 演示包使用 `SMS_PROVIDER=mock`，验证码接口会直接返回 `dev_code`。生产环境必须更换 `SECRET_KEY` 并关闭 mock 短信。

## 3. 部署方式

### A. 单链接全栈部署（推荐用于临时演示）

`app/main.py` 已在所有 API 路由注册之后挂载 `static/`，因此一个 Python 服务同时提供页面和接口：

```bash
PORT=8000 python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

适合任意支持 Python 的单端口托管环境。数据库用随项目自带的 SQLite，无需 MySQL/Redis/MinIO。

### B. 前端上 Cloudflare Pages

1. 把 `static/` 目录作为 Pages 的构建输出目录（无构建命令）；
2. 修改 `static/config.js`，把 `window.HUNNAN_API_BASE` 指向方式 A 的后端地址；
3. 后端需开启 CORS（`CORS_ORIGINS=*`，演示包已默认开启）。

Cloudflare Pages 只托管静态文件，无法运行 FastAPI，因此后端必须另外部署在 Python 运行环境。

## 4. 数据库说明

- 默认 `DATABASE_URL=sqlite:///./data/platform.db`，数据库文件随仓库一起发布；
- `SEED_ON_STARTUP=true` 时服务启动自动建表并灌入演示数据；
- 演示环境重启后写入会保留在文件里；若托管环境文件系统是临时的，重启会回到种子数据状态；
- 生产环境再按原后端 README 切换到 MySQL 8。

## 5. 安全提醒

- `SECRET_KEY` 默认值为演示值，上线前务必修改；
- 演示账号密码写死在种子数据里，仅供展示；
- 本包不含任何真实用户数据。
