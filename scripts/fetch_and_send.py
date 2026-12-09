import argparse
import datetime as dt
import os
import smtplib
import sys
import time
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

import markdown
from ddgs import DDGS
from openai import OpenAI

DEFAULT_TO_EMAIL = "linyuhan12345@qq.com"
DEFAULT_MODEL = "openai/gpt-4o-mini"
GITHUB_MODELS_ENDPOINT = "https://models.github.ai/inference"

SMTP_PRESETS = {
    "qq.com": ("smtp.qq.com", 465),
    "foxmail.com": ("smtp.qq.com", 465),
    "gmail.com": ("smtp.gmail.com", 465),
    "163.com": ("smtp.163.com", 465),
    "126.com": ("smtp.126.com", 465),
}


def get_beijing_now() -> dt.datetime:
    tz_bj = dt.timezone(dt.timedelta(hours=8))
    return dt.datetime.now(tz_bj)


def search_competitions(now_bj: dt.datetime) -> list[dict[str, str]]:
    year = now_bj.year
    next_year = year + 1
    queries = [
        ("华为昇腾", f"华为昇腾 大模型 算法 创新大赛 算子挑战赛 报名 截止时间 {year} {next_year}"),
        ("阿里云天池", f"阿里云 天池 大模型 算法 竞赛 报名 截止时间 {year} {next_year}"),
        ("腾讯", f"腾讯 大模型 算法 比赛 广告算法大赛 开悟 犀牛鸟 报名 截止时间 {year} {next_year}"),
        ("综合平台", f"大模型 算法 竞赛 比赛 报名 截止时间 CCF DataFountain Kaggle {year} {next_year}"),
    ]

    results: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    with DDGS() as ddgs:
        for category, query in queries:
            try:
                hits = ddgs.text(query, region="cn-zh", max_results=6)
                for item in hits or []:
                    href = (item.get("href") or "").strip()
                    title = (item.get("title") or "").strip()
                    body = (item.get("body") or "").strip()
                    if not href or href in seen_urls:
                        continue
                    seen_urls.add(href)
                    results.append(
                        {
                            "category": category,
                            "title": title,
                            "href": href,
                            "body": body,
                        }
                    )
            except Exception as exc:
                print(f"[WARN] 搜索「{category}」失败: {exc}", file=sys.stderr)
            time.sleep(1.0)

    return results


def format_fallback_markdown(results: list[dict[str, str]], today: str) -> str:
    if not results:
        return f"截至 {today} 暂未检索到新的大模型与算法竞赛信息，请稍后直接访问昇腾社区、阿里云天池、腾讯高校合作或 Kaggle 官网查看。"

    lines = [f"以下为 {today} 自动检索到的最新大模型与算法竞赛相关网页（按平台分类）：\n"]
    by_cat: dict[str, list[dict[str, str]]] = {}
    for item in results:
        by_cat.setdefault(item["category"], []).append(item)

    for cat, items in by_cat.items():
        lines.append(f"## {cat}\n")
        for it in items:
            lines.append(f"- **[{it['title']}]({it['href']})**：{it['body']}")
        lines.append("")
    return "\n".join(lines)


def summarize_with_github_models(
    token: str,
    model: str,
    today: str,
    results: list[dict[str, str]],
) -> str:
    if not results:
        return format_fallback_markdown(results, today)

    context_blocks = []
    for idx, item in enumerate(results, start=1):
        context_blocks.append(
            f"[{idx}] 分类: {item['category']}\n"
            f"标题: {item['title']}\n"
            f"链接: {item['href']}\n"
            f"摘要: {item['body']}"
        )
    context_text = "\n\n".join(context_blocks)

    prompt = f"""今天是 {today}（北京时间）。以下是刚刚实时联网搜索到的关于大模型与算法比赛的网页结果：

{context_text}

请你严格基于以上检索结果，整理一份结构清晰、简洁实用的中文 Markdown 比赛周报，要求：
1. 按平台分节：**一、华为昇腾**、**二、阿里云天池**、**三、腾讯**、**四、其他平台（CCF / DataFountain / Kaggle 等）**。
2. 优先列出**报名尚未截止**或**即将开赛**的重点赛事；如果某个大厂在检索结果中暂无正在报名的比赛，请客观说明当前暂无在报赛事，并简要给出检索到的最新动态或下届参考时间。
3. 每个比赛必须包含：
   - **比赛名称**（带官方/来源链接）
   - **报名时间 / 截止时间**（严格依据检索结果，未提及的请注明“以官网公告为准”，不要编造日期）
   - **比赛内容简要概括**（赛题方向、亮点或奖金）
4. 直接输出 Markdown 正文，不要加多余开场白或结束语。"""

    client = OpenAI(base_url=GITHUB_MODELS_ENDPOINT, api_key=token)
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "你是一个严谨的 AI 竞赛信息整理助手，只基于给定搜索结果进行总结，不编造事实或日期。"},
            {"role": "user", "content": prompt},
        ],
        temperature=0.2,
        max_tokens=2000,
    )

    content = (response.choices[0].message.content or "").strip()
    if not content:
        raise RuntimeError("GitHub Models 返回内容为空。")
    return content


def render_html(md_content: str, results: list[dict[str, str]], today: str) -> str:
    body_html = markdown.markdown(
        md_content,
        extensions=["extra", "sane_lists", "nl2br"],
    )

    sources_html = ""
    if results:
        items = "".join(
            f'<li><a href="{it["href"]}" style="color:#1a73e8;text-decoration:none;">[{it["category"]}] {it["title"]}</a></li>'
            for it in results[:12]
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

    now_bj = get_beijing_now()
    today = now_bj.strftime("%Y-%m-%d")
    subject = f"每周大模型与算法比赛汇总（{today}）"

    print(f"[{today}] 正在联网搜索最新大模型与算法比赛...")
    results = search_competitions(now_bj)
    print(f"共检索到 {len(results)} 条相关网页结果。")

    github_token = os.environ.get("GITHUB_TOKEN", "").strip()
    model = os.environ.get("LLM_MODEL", "").strip() or DEFAULT_MODEL

    if github_token:
        try:
            print(f"正在使用 GitHub Models ({model}) 整理比赛汇总...")
            md_content = summarize_with_github_models(github_token, model, today, results)
        except Exception as exc:
            print(f"[WARN] GitHub Models 整理失败，将降级为直接输出检索列表: {exc}", file=sys.stderr)
            md_content = format_fallback_markdown(results, today)
    else:
        print("[INFO] 未提供 GITHUB_TOKEN，直接输出检索列表。")
        md_content = format_fallback_markdown(results, today)

    html_body = render_html(md_content, results, today)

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
