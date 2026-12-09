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
import requests
from openai import OpenAI

DEFAULT_TO_EMAIL = "linyuhan12345@qq.com"
# deepseek-flash 是当前 DeepSeek-V4.1-Flash 的官方模型名（deepseek-v4-flash 也会自动路由到此模型）
DEFAULT_MODEL = "deepseek-flash"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_SEARCH_URL = "https://api.deepseek.com/v1/tools/search"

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


def deepseek_search(api_key: str, now_bj: dt.datetime) -> list[dict[str, str]]:
    year = now_bj.year
    next_year = year + 1
    queries = [
        ("华为昇腾", f"华为昇腾 AI创新大赛 算子挑战赛 大模型 报名 截止时间 {year} {next_year}"),
        ("阿里云天池", f"site:tianchi.aliyun.com 大模型 算法 大赛 报名 截止时间 {year} {next_year}"),
        ("阿里云天池", f"阿里云 天池 大模型 算法 竞赛 报名 截止时间 {year} {next_year}"),
        ("腾讯", f"腾讯 大模型 算法 比赛 广告算法大赛 开悟 犀牛鸟 报名 截止时间 {year} {next_year}"),
        ("综合平台", f"大模型 算法 竞赛 比赛 报名 截止时间 CCF DataFountain Kaggle {year} {next_year}"),
    ]

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    results: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for category, query in queries:
        try:
            resp = requests.post(
                DEEPSEEK_SEARCH_URL,
                headers=headers,
                json={
                    "query": query,
                    "count": 6,
                    "need_content": True,
                },
                timeout=30,
            )
            resp.raise_for_status()
            payload = resp.json()
            for item in payload.get("results", []) or []:
                url = (item.get("url") or "").strip()
                title = (item.get("title") or "").strip()
                summary = (item.get("summary") or "").strip()
                content = (item.get("content") or "").strip()
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                results.append(
                    {
                        "category": category,
                        "title": title,
                        "url": url,
                        "summary": summary,
                        "content": content[:800],
                    }
                )
        except Exception as exc:
            print(f"[WARN] DeepSeek Search「{category}」失败: {exc}", file=sys.stderr)
        time.sleep(0.5)

    return results


def summarize_from_search(
    api_key: str,
    model: str,
    today: str,
    results: list[dict[str, str]],
) -> str:
    context_blocks = []
    for idx, item in enumerate(results, start=1):
        snippet = item["summary"]
        if item["content"]:
            snippet = f"{snippet}\n正文节选: {item['content']}" if snippet else item["content"]
        context_blocks.append(
            f"[{idx}] 分类: {item['category']}\n"
            f"标题: {item['title']}\n"
            f"链接: {item['url']}\n"
            f"内容: {snippet}"
        )
    context_text = "\n\n".join(context_blocks)

    prompt = f"""今天是 {today}（北京时间）。以下是通过 DeepSeek 搜索接口实时检索到的网页信息：

{context_text}

请你严格筛选并整理一份高质量的《每周大模型与算法比赛汇总》（中文 Markdown），必须遵守以下规则：
1. **严格去噪**：剔除所有营销广告、培训课程、无关博客、纯新闻水帖以及明显已过报名截止日期的历史旧赛事。
2. **只保留真正有价值的赛事**：优先列出在 {today} 之后**报名尚未截止**或**即将开放报名**的大模型/算法竞赛（含高校/科研专项挑战赛）。如果某个平台当前检索不到在报赛事，只需一句话说明当前暂无新开在报赛事，并给出检索到的下一届预计时间即可，宁缺毋滥，绝不凑数。
3. **按平台分节**：
   - ## 一、华为昇腾
   - ## 二、阿里云天池
   - ## 三、腾讯
   - ## 四、其他重点平台（CCF / DataFountain / Kaggle 等）
4. **每个比赛固定包含以下字段**：
   - **比赛名称**（使用 Markdown 链接指向官方/来源网址）
   - **主办方**
   - **报名时间 / 截止时间**（严格依据检索材料写出精确日期；若材料未注明开始时间则只写截止时间，切勿编造）
   - **比赛内容简要概括**（2-3 句话说清赛题方向、技术考察点与奖金/亮点）
5. 直接输出干净的 Markdown 正文，不要加多余开场白或寒暄。"""

    client = OpenAI(base_url=DEEPSEEK_BASE_URL, api_key=api_key)
    messages = [
        {
            "role": "system",
            "content": "你是一名专业的 AI 与算法竞赛情报整理助手，只基于真实检索材料提取有效赛事信息，严格去噪、绝不编造日期或链接。",
        },
        {"role": "user", "content": prompt},
    ]

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=0.2,
        max_tokens=16384,
    )

    choice = response.choices[0]
    content = (choice.message.content or "").strip()
    if not content:
        print(
            f"[WARN] 首次调用返回空 content（finish_reason={choice.finish_reason}），尝试关闭思考模式重试...",
            file=sys.stderr,
        )
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.2,
            max_tokens=8192,
            extra_body={"thinking": {"type": "disabled"}},
        )
        choice = response.choices[0]
        content = (choice.message.content or "").strip()

    if not content:
        raise RuntimeError(f"DeepSeek 返回内容为空（finish_reason={choice.finish_reason}）。")
    return content


def collect_via_builtin_web_search(api_key: str, model: str, today: str) -> str:
    """Fallback: let DeepSeek server-side web search tool search & summarize directly."""
    prompt = f"""今天是 {today}（北京时间）。请你使用联网搜索，搜集当前正在开放报名或即将开放报名的大模型与算法比赛，重点关注：
1. 华为昇腾（昇腾AI创新大赛、算子挑战赛、昇思等）
2. 阿里云（天池大赛等）
3. 腾讯（腾讯广告算法大赛、开悟、犀牛鸟等）
4. 其他知名 AI 与算法竞赛平台（CCF BDCI、DataFountain、Kaggle 等）

请严格过滤已截止赛事与广告水帖，按平台分节输出中文 Markdown，每个比赛包含：比赛名称（带链接）、主办方、报名时间/截止时间、比赛内容简要概括。宁缺毋滥，不要编造日期。"""

    resp = requests.post(
        f"{DEEPSEEK_BASE_URL}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": "你是一名专业的 AI 与算法竞赛情报整理助手，严格基于联网检索结果输出，绝不编造。"},
                {"role": "user", "content": prompt},
            ],
            "tools": [{"type": "deepseek_web_search"}],
            "temperature": 0.2,
        },
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    content = (data["choices"][0]["message"].get("content") or "").strip()
    if not content:
        raise RuntimeError("DeepSeek 内置联网搜索返回为空。")
    return content


def render_html(md_content: str, results: list[dict[str, str]], today: str) -> str:
    body_html = markdown.markdown(
        md_content,
        extensions=["extra", "sane_lists", "nl2br"],
    )

    sources_html = ""
    if results:
        items = "".join(
            f'<li><a href="{it["url"]}" style="color:#1a73e8;text-decoration:none;">[{it["category"]}] {it["title"]}</a></li>'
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
      本邮件由 GitHub Actions + DeepSeek 自动生成并发送（每周五 09:00 北京时间）。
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
    parser = argparse.ArgumentParser(description="Collect LLM/algorithm competitions via DeepSeek and send email.")
    parser.add_argument("--dry-run", action="store_true", help="Only generate preview HTML without sending email.")
    args = parser.parse_args()

    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        print("ERROR: 缺少环境变量 DEEPSEEK_API_KEY。", file=sys.stderr)
        return 1

    model = os.environ.get("DEEPSEEK_MODEL", "").strip() or DEFAULT_MODEL
    now_bj = get_beijing_now()
    today = now_bj.strftime("%Y-%m-%d")
    subject = f"每周大模型与算法比赛汇总（{today}）"

    print(f"[{today}] 正在调用 DeepSeek Search API 联网检索最新比赛...")
    results = deepseek_search(api_key=api_key, now_bj=now_bj)
    print(f"DeepSeek Search 共返回 {len(results)} 条网页结果。")

    if results:
        print(f"正在使用 {model} 去噪筛选并整理比赛汇总...")
        md_content = summarize_from_search(api_key=api_key, model=model, today=today, results=results)
    else:
        print(f"DeepSeek Search 无结果，切换为 {model} 内置联网搜索...")
        md_content = collect_via_builtin_web_search(api_key=api_key, model=model, today=today)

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
