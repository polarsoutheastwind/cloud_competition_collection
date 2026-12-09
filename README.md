# 每周大模型与算法比赛汇总（GitHub Actions 云端自动版）

每周五上午 **09:00（北京时间）** 在 GitHub 云端自动运行，**无需开机、无需打开 Antigravity**。脚本会调用 Gemini API（自带 Google 联网搜索）搜集华为昇腾、阿里云天池、腾讯、CCF、DataFountain、Kaggle 等平台的大模型与算法竞赛，整理报名时间、截止时间与比赛简介，并通过邮件发送到 `linyuhan12345@qq.com`。

---

## 5 分钟部署步骤

### 第一步：上传到 GitHub 仓库
1. 在 GitHub 上新建一个仓库（推荐设为 **Private 私有仓库**，免费额度足够每周跑一次）。
2. 把本目录（`d:\antigravity`）下的所有文件推送到该仓库：
   ```bash
   git init
   git add .
   git commit -m "feat: add weekly AI competitions digest workflow"
   git branch -M main
   git remote add origin https://github.com/<你的用户名>/<你的仓库名>.git
   git push -u origin main
   ```

### 第二步：准备 2 个免费凭证
1. **Gemini API Key（免费）**：
   - 打开 [Google AI Studio](https://aistudio.google.com/apikey) → 点击 **Create API key**，复制生成的 Key。
2. **发信邮箱授权码（二选一，推荐 QQ 邮箱）**：
   - **用 QQ 邮箱发（推荐）**：登录 QQ 邮箱网页版 → **设置** → **账户** → 开启 **POP3/IMAP/SMTP 服务** → 生成 **16 位授权码**。
   - **用 Gmail 发**：在 Google 账号安全设置中开启两步验证，然后生成 **应用专用密码（App Password）**。

### 第三步：在 GitHub 仓库配置 Secrets
打开你的 GitHub 仓库页面 → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**，依次添加以下 3 个 Secret：

| Secret 名称 | 填写内容 |
| :--- | :--- |
| `GEMINI_API_KEY` | Google AI Studio 的 API Key |
| `SMTP_USER` | 发信邮箱地址（如 `linyuhan12345@qq.com` 或 `gripjaja717@gmail.com`） |
| `SMTP_PASS` | 对应的 **QQ 邮箱 16 位授权码** 或 **Gmail 应用专用密码**（不是邮箱登录密码） |

> 收件邮箱默认就是 `linyuhan12345@qq.com`；脚本也会根据 `SMTP_USER` 自动识别 QQ / Gmail / 163 的 SMTP 服务器，无需额外配置。如需更改收件人，可额外添加 `TO_EMAIL` Secret。

### 第四步：手动试运行验证
1. 打开仓库的 **Actions** 标签页。
2. 左侧点击 **每周大模型与算法比赛汇总** → 右侧点击 **Run workflow** 按钮立即运行一次。
3. 等待约 30 秒，去 `linyuhan12345@qq.com` 查收邮件即可！之后每周五上午 9:00（北京时间）都会自动执行。

> **小提示**：GitHub Actions 免费仓库如果连续 **60 天没有任何代码提交**，定时任务会自动暂停，届时 GitHub 会发邮件提醒，点一下启用即可恢复。
