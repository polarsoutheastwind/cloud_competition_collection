import argparse
import datetime as dt
import os
import smtplib
import sys
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

import markdown
from google import genai
from google.genai import types

DEFAULT_TO_EMAIL = "linyuhan12345@qq.com"
DEFAULT_MODEL = "gemini-3.5-flash-lite"

SMTP_PRESETS = {
    "qq.com": ("smtp.qq.com", 465),
    "foxmail.com": ("smtp.qq.com", 465),
    "gmail.com": ("smtp.gmail.com", 465),
    "163.com": ("smtp.163.com", 465),
    "126.com": ("smtp.126.com", 465),
}


def get_beijing_today() -> str:
    tz_bj = dt.timezone(dt.timedelta(hours=8))
    return dt.datetime.now(tz_bj).strftime("%Y-%m-%d")


def build_prompt(today: str) -> str:
    return f"""今天是 {today}（北京时间）。请你联网搜索当前**正在开放报名**或**即将开放报名**的大模型与算法类竞赛，重点覆盖以下平台：
1. 华为昇腾（昇腾AI创新大赛、算子挑战赛、昇思相关赛事等）
2. 阿里云（天池大赛、通义相关赛事等）
3. 腾讯（腾讯广告算法大赛、开悟、犀牛鸟、混元相关赛事等）
4. 其他知名 AI 与算法竞赛平台（如 CCF BDCI、DataFountain、Kaggle 等）

要求：
- 严格以 {today} 为基准，优先筛选**报名尚未截止**的比赛；如果某个重点大厂当前暂无正在报名的赛事，简要说明下一届预计时间即可。
- 按平台分节输出，每个比赛必须包含以下字段：
  - **主办方**
  - **报名时间 / 报名截止时间**（请标明具体日期；如官网未公布开始时间则写明截止时间）
  - **比赛内容简要概括**（赛题方向、亮点或奖金池）
  - **官方链接**（尽量提供可访问的官方网址）
- 请直接输出结构清晰的中文 Markdown，不要包含多余的开场白或结束语。
"""


def collect_competitions(api_key: str, model: str, today: str) -> tuple[str, list[tuple[str, str]]]:
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=build_prompt(today),
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.2,
        ),
    )

    text = (response.text or "").strip()
    if not text:
        raise RuntimeError("Gemini 返回内容为空，请检查 API Key、配额或模型名称。")

    sources: list[tuple[str, str]] = []
    seen_urls: set[str] = set()
    try:
        candidates = response.candidates or []
        if candidates and candidates[0].grounding_metadata:
            chunks = candidates[0].grounding_metadata.grounding_chunks or []
            for chunk in chunks:
                web = getattr(chunk, "web", None)
                if web and getattr(web, "uri", None) and web.uri not in seen_urls:
                    seen_urls.add(web.uri)
                    title = getattr(web, "title", None) or web.uri
                    sources.append((title, web.uri))
    except Exception:
        pass

    return text, sources


def render_html(md_content: str, sources: list[tuple[str, str]], today: str) -> str:
    body_html = markdown.markdown(
        md_content,
        extensions=["extra", "sane_lists", "nl2br"],
    )

    sources_html = ""
    if sources:
        items = "".join(
            f'<li><a href="{uri}" style="color:#1a73e8;text-decoration:none;">{title}</a></li>'
            for title, uri in sources[:12]
        )
        sources_html = f"""
        <hr style="border:none;border-top:1px solid #e5e7eb;margin:24px 0;">
        <h3 style="font-size:15px;color:#374151;margin-bottom:8px;">参考检索来源</h3>
        <ul style="padding-left:20px;color:#4b5563;font-size:13px;line-height:1.7;">{items}</ul>
        """

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"></head>
<body style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;background:#f5f7fa;margin:0;padding:24px;">
  <div style="max-width:720px;margin:0 auto;background:#ffffff;border-radius:10px;padding:28px 32px;box-shadow:0 2px 8px rgba(0,0,0,0.06);color:#1f2937;line-height:1.75;font-size:15px;">
    <h1 style="font-size:22px;margin-top:0;color:#111827;border-bottom:2px solid #2563eb;padding-bottom:10px;">
      每周大模型与算法比赛汇总（{today}）
    </h1>
    {body_html}
    {sources_html}
    <p style="margin-top:24px;font-size:12px;color:#9ca3af;">
      本邮件由 GitHub Actions 云端定时任务自动生成并发送（每周五 09:00 北京时间）。
    </p>
  </div>
</body>
</html>
"""


def resolve_smtp(smtp_user: str, smtp_host: str, smtp_port_str: str) -> tuple[str, int]:
    if smtp_host:
        port = int(smtp_port_str) if smtp_port_str else 465
        return smtp_host, port

    domain = smtp_user.split("@")[-1].lower().strip()
    if domain in SMTP_PRESETS:
        host, default_port = SMTP_PRESETS[domain]
        port = int(smtp_port_str) if smtp_port_str else default_port
        return host, port

    raise ValueError(
        f"无法根据邮箱后缀 '{domain}' 自动推断 SMTP 服务器，请在 GitHub Secrets 中显式设置 SMTP_HOST。"
    )


def send_email(
    smtp_user: str,
    smtp_pass: str,
    to_email: str,
    subject: str,
    html_body: str,
    smtp_host: str = "",
    smtp_port_str: str = "",
) -> None:
    host, port = resolve_smtp(smtp_user, smtp_host, smtp_port_str)

    msg = MIMEText(html_body, "html", "utf-8")
    msg["From"] = formataddr((str(Header("大模型比赛周报助手", "utf-8")), smtp_user))
    msg["To"] = to_email
    msg["Subject"] = Header(subject, "utf-8")

    with smtplib.SMTP_SSL(host, port, timeout=30) as server:
        server.login(smtp_user, smtp_pass)
        server.sendmail(smtp_user, [to_email], msg.as_string())


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect LLM/algorithm competitions and send email digest.")
    parser.add_argument("--dry-run", action="store_true", help="Only generate preview HTML without sending email.")
    args = parser.parse_args()

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("ERROR: 缺少环境变量 GEMINI_API_KEY。", file=sys.stderr)
        return 1

    model = os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL
    today = get_beijing_today()
    subject = f"每周大模型与算法比赛汇总（{today}）"

    print(f"[{today}] 正在使用 {model} 联网搜集最新大模型与算法比赛...")
    md_content, sources = collect_competitions(api_key=api_key, model=model, today=today)
    html_body = render_html(md_content, sources, today)

    if args.dry_run:
        out_path = f"preview_{today}.html"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(html_body)
        print(f"Dry-run 完成，已保存预览文件：{out_path}")
        return 0

    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_port = os.environ.get("SMTP_PORT", "").strip()
    to_email = os.environ.get("TO_EMAIL", "").strip() or DEFAULT_TO_EMAIL

    if not smtp_user or not smtp_pass:
        print("ERROR: 缺少环境变量 SMTP_USER 或 SMTP_PASS。", file=sys.stderr)
        return 1

    print(f"正在发送邮件至 {to_email} ...")
    send_email(
        smtp_user=smtp_user,
        smtp_pass=smtp_pass,
        to_email=to_email,
        subject=subject,
        html_body=html_body,
        smtp_host=smtp_host,
        smtp_port_str=smtp_port,
    )
    print("邮件发送成功！")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
