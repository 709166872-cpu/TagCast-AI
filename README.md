# TagCast / 标铸

全链路 AI 数据标注平台。覆盖数据管理、智能标注、模型训练与评测，支持文本、图像、音频、视频、3D 点云五种模态。

## 快速开始（本地开发）

### 环境要求

- **Python** 3.11+
- **Redis**（可选，不装也能跑，token 黑名单功能会降级）
- **Git**

### 1. 克隆项目

```bash
git clone https://github.com/709166872-cpu/TagCast-AI.git
cd tagcast
```

### 2. 安装后端依赖

```bash
cd backend
pip install -r requirements.txt
```

### 3. 配置环境变量

```bash
# 复制示例配置
cp .env.example .env
```

编辑 `backend/.env`，至少设置：

```env
# 开发环境使用 SQLite，无需装 PostgreSQL
DATABASE_URL=sqlite:///./tagcast_dev.db

# 必填：JWT 密钥（至少 32 位随机字符串）
SECRET_KEY=change-me-to-a-random-secret-key-at-least-32-chars

# 超级管理员初始账号（首次启动自动创建）
SA_USERNAME=superadmin
SA_EMAIL=admin@example.com
SA_PASSWORD=Admin@2025!Secure
```

### 4. 启动服务

**方式一：一键启动（Windows）**

```bash
# 在项目根目录
start-dev.bat
```

**方式二：手动启动**

```bash
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 5. 访问

| 页面 | 地址 |
|------|------|
| 首页 | http://localhost:8000 |
| 登录 | http://localhost:8000/pages/login.html |
| 超管后台 | http://localhost:8000/pages/super-admin/dashboard.html |
| API 文档 | http://localhost:8000/docs |

## 演示账号

按上述步骤配置 `.env` 并启动后，使用以下账号登录：

| 角色 | 用户名 | 密码 |
|------|--------|------|
| 超级管理员 | `superadmin` | `Admin@2025!Secure` |
| 标注员 | `demo_user` | `Demo@2025!Test` |

> 超管账号拥有全部权限，登录后可进入 [超管后台](/pages/super-admin/dashboard.html)。  
> 标注员为普通角色，也可通过注册页面自行创建新用户。  
> **生产环境请务必修改以上默认密码。**

对应的 `.env` 配置：

```env
SA_USERNAME=superadmin
SA_EMAIL=admin@example.com
SA_PASSWORD=Admin@2025!Secure
```

## 环境变量说明

| 变量 | 必填 | 默认值 | 说明 |
|------|------|--------|------|
| `SECRET_KEY` | 是 | — | JWT 签名密钥，生产环境至少 32 位随机字符串 |
| `DATABASE_URL` | 是 | SQLite（开发） | 数据库连接字符串 |
| `REDIS_URL` | 否 | `redis://localhost:6379/0` | Redis 连接地址 |
| `ENV` | 否 | `development` | 环境标识，影响弱密钥检查等行为 |
| `SA_USERNAME` | 否 | `superadmin` | 超管用户名 |
| `SA_EMAIL` | 否 | `admin@example.com` | 超管邮箱 |
| `SA_PASSWORD` | 是* | — | 超管密码（不设置则跳过自动创建） |
| `DB_PASSWORD` | 是* | `postgres` | PostgreSQL 密码（Docker 部署时） |
| `FRONTEND_URL` | 否 | `http://localhost` | 前端地址（CORS） |
| `MAX_UPLOAD_FILE_SIZE` | 否 | `104857600` | 单文件上传大小限制（字节） |
| `UPLOAD_DIR` | 否 | `./uploads` | 文件上传存储目录 |

## 功能概览

- **数据管理** — 数据集创建、版本管理、多格式导入导出（JSON / CSV / XLSX）
- **智能标注** — 多模态标注工作区，支持目标检测、图像分类、文本 QA、音视频标注、3D 点云等
- **标签体系** — 标签库管理、标注模板、标签集复用
- **质量控制** — 审核工作区、质检流程、标注一致性校验
- **模型评测** — 多模型对比、文本/图像/音频/视频/3D 评测工作区
- **团队协作** — 多角色权限（超管 / 管理员 / 标注员）、团队管理、操作日志审计
- **超级管理员** — 独立管理后台，用户管理、项目管理、系统配置、运营数据

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python 3.11 + FastAPI + SQLAlchemy + Alembic |
| 数据库 | PostgreSQL 16（生产） / SQLite（开发） |
| 缓存 | Redis 7 |
| 前端 | 原生 HTML / CSS / JavaScript（无框架） |
| 反向代理 | Nginx |
| 容器化 | Docker + Docker Compose |

## 项目结构

```
tagcast/
├── assets/              # 前端静态资源（CSS / JS / 图片）
├── pages/               # 前端页面（HTML）
├── index.html           # 首页（落地页）
├── backend/             # 后端代码
│   ├── app/
│   │   ├── main.py          # FastAPI 入口
│   │   ├── config.py        # 配置管理
│   │   ├── database.py      # 数据库连接
│   │   ├── models/          # SQLAlchemy 数据模型
│   │   ├── routers/         # API 路由
│   │   ├── schemas/         # Pydantic 校验
│   │   ├── services/        # 业务逻辑
│   │   ├── utils/           # 工具函数（安全、校验等）
│   │   └── middleware/      # 中间件（审计、限流）
│   ├── alembic/             # 数据库迁移
│   ├── tests/               # 测试
│   ├── requirements.txt
│   └── Dockerfile
├── nginx/               # Nginx 配置
├── scripts/             # 运维脚本（数据库备份等）
├── docker-compose.yml   # 生产部署编排
└── start-dev.bat        # Windows 开发启动脚本
```

## 生产部署（Docker Compose）

### 1. 准备环境变量

```bash
# 在项目根目录
cp .env.example .env
```

编辑 `.env`：

```env
# 必填：生成强密钥
SECRET_KEY=<运行 python -c "import secrets; print(secrets.token_hex(32))" 生成>

# 数据库密码
DB_PASSWORD=your_strong_db_password

# 完整数据库连接（密码要与上面一致）
DATABASE_URL=postgresql://postgres:your_strong_db_password@postgres:5432/tagcast

# Redis
REDIS_URL=redis://redis:6379/0

# 环境
ENV=production

# 前端域名（用于 CORS）
FRONTEND_URL=https://your-domain.com

# 超管账号
SA_USERNAME=superadmin
SA_EMAIL=admin@your-domain.com
SA_PASSWORD=YourStrongPassword123!
```

### 2. 启动服务

```bash
docker compose up -d
```

这会启动 4 个容器：

| 服务 | 端口 | 说明 |
|------|------|------|
| `nginx` | 80 / 443 | 反向代理 + 静态文件 |
| `backend` | 8000（内部） | FastAPI 后端 |
| `postgres` | 5432（内部） | PostgreSQL 数据库 |
| `redis` | 6379（内部） | Redis 缓存 |

### 3. HTTPS 配置（可选）

将 SSL 证书放入 `nginx/certs/` 目录：

```
nginx/certs/fullchain.pem
nginx/certs/privkey.pem
```

然后编辑 `nginx/nginx.conf`，取消 HTTPS server 块的注释。

### 4. 数据库备份

```bash
./scripts/backup-db.sh
```

可配合 cron 定时备份：

```bash
# 每天凌晨 2 点备份
0 2 * * * /path/to/tagcast/scripts/backup-db.sh
```

## 测试

```bash
cd backend
python -m pytest tests/ -v
```

## License

MIT
