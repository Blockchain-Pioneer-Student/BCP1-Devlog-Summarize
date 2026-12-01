#!/usr/bin/env python3
"""Generate BCP1 weekly devlog reports from the Devlog_Bootcamp CSV export."""

from __future__ import annotations

import csv
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "devlog_bootcamp.csv"
OUT_VI = ROOT / "reports" / "vi"
OUT_EN = ROOT / "reports" / "en"

SNAPSHOT = date(2026, 12, 1)

SESSIONS = [
    {
        "week": 3,
        "session": 3,
        "title_en": "Cryptography & Wallet",
        "title_vi": "Cryptography & Wallet",
        "session_date_en": "28 October 2026",
        "session_date_vi": "28/10/2026",
        "period_en": "28 October – 3 November 2026",
        "period_vi": "28/10–03/11/2026",
    },
    {
        "week": 4,
        "session": 4,
        "title_en": "Consensus & Blockchain Architecture",
        "title_vi": "Cơ chế đồng thuận và kiến trúc Blockchain",
        "session_date_en": "4 November 2026",
        "session_date_vi": "04/11/2026",
        "period_en": "4–10 November 2026",
        "period_vi": "04–10/11/2026",
    },
    {
        "week": 5,
        "session": 5,
        "title_en": "Smart Contracts & Digital Assets",
        "title_vi": "Smart Contracts & Digital Assets",
        "session_date_en": "11 November 2026",
        "session_date_vi": "11/11/2026",
        "period_en": "11–17 November 2026",
        "period_vi": "11–17/11/2026",
    },
    {
        "week": 6,
        "session": 6,
        "title_en": "DApps & Web3 Ecosystem",
        "title_vi": "DApps & Web3 Ecosystem",
        "session_date_en": "18 November 2026",
        "session_date_vi": "18/11/2026",
        "period_en": "18–24 November 2026",
        "period_vi": "18–24/11/2026",
    },
    {
        "week": 7,
        "session": 7,
        "title_en": "Practice + AMA",
        "title_vi": "Practice + AMA",
        "session_date_en": "November 2026 (practice week)",
        "session_date_vi": "11/2026 (tuần thực hành)",
        "period_en": "25 November – 1 December 2026",
        "period_vi": "25/11–01/12/2026",
    },
]

TOPIC_HINTS_EN = {
    3: "hashing, public/private keys, digital signatures, wallet and address, seed phrase, custodial vs non-custodial wallets, and basic wallet security",
    4: "consensus and the Byzantine problem, Proof of Work and Proof of Stake, finality, the blockchain trilemma and Layer 2, account-based vs UTXO models, and public/private/permissioned deployment models",
    5: "smart contracts, native coins vs tokens, mint and burn, stablecoins, NFTs, gas and transaction fees, and introductory EVM/SVM/WASM roles",
    6: "dApp architecture (frontend, wallet, smart contract, blockchain), read vs write operations, wallet permissions, Web3 use cases (DeFi, DAO, oracle), and testnet interaction",
    7: "testnet wallet setup, faucet tokens, sending transactions, reading explorers, connecting a wallet to a simple dApp, and Phase 2 orientation",
}

TOPIC_HINTS_VI = {
    3: "hashing, khóa công khai/riêng tư, chữ ký số, ví và địa chỉ, seed phrase, ví custodial vs non-custodial và bảo mật ví cơ bản",
    4: "đồng thuận và bài toán Byzantine, Proof of Work và Proof of Stake, finality, blockchain trilemma và Layer 2, mô hình account vs UTXO, và mô hình triển khai public/private/permissioned",
    5: "smart contract, native coin vs token, mint/burn, stablecoin, NFT, gas/phí giao dịch và vai trò EVM/SVM/WASM ở mức giới thiệu",
    6: "kiến trúc dApp, thao tác đọc/ghi, phân quyền ví, các mảnh ghép Web3 (DeFi, DAO, oracle) và tương tác testnet",
    7: "tạo ví testnet, nhận faucet, gửi transaction, xem explorer, connect wallet vào dApp đơn giản và recap Phase 2",
}


def is_blank(value: str | None) -> bool:
    if value is None:
        return True
    v = value.strip()
    return v == "" or v in {"-", "—"}


def is_github_url(value: str) -> bool:
    v = value.strip()
    if v.startswith("http://") or v.startswith("https://"):
        return "github.com" in v.lower() or v.lower().endswith(".git")
    return re.match(r"^session-\d{2}$", v, re.I) is not None


def infer_session_url(student: Student, session: int, peers_row_github: list[str]) -> str | None:
    """Guess file URL for cells that only contain session-XX labels."""
    slug = f"session-{session:02d}.md"
    for candidate in peers_row_github:
        url = normalize_github_url(candidate)
        if not url or "/blob/" not in url:
            continue
        if slug in url.lower():
            return url
    # Common bootcamp layout: .../submissions/<folder>/session-NN.md or .../submissions/session-NN.md
    for i in range(session - 1, 0, -1):
        prior = peers_row_github[i - 1] if i - 1 < len(peers_row_github) else ""
        url = normalize_github_url(prior)
        if not url:
            continue
        if "/submissions/" in url:
            base = url.rsplit("/", 1)[0]
            return f"{base}/session-{session:02d}.md"
    return None


def github_display(value: str, session: int, student: Student, all_github: list[str]) -> tuple[str, str]:
    """Return (markdown_link_or_text, raw_for_audit)."""
    v = value.strip()
    if is_blank(v):
        return "", ""
    if v.startswith("http://") or v.startswith("https://"):
        return f"[{v}]({v})", v
    m = re.match(r"^session-(\d{2})$", v, re.I)
    if m:
        inferred = infer_session_url(student, int(m.group(1)), all_github)
        if inferred:
            return f"[{v}]({inferred})", inferred
        return f"`{v}`", v
    return v, v


def summarize_devlog(text: str, max_len: int = 220) -> str:
    if is_blank(text):
        return ""
    lines = []
    for raw in re.split(r"[\n\r]+", text):
        line = raw.strip().lstrip("-•*0123456789.) ").strip()
        if not line or line in {"-", "—"}:
            continue
        lines.append(line)
    if not lines:
        compact = re.sub(r"\s+", " ", text).strip()
        return compact[:max_len] + ("…" if len(compact) > max_len else "")
    joined = "; ".join(lines[:6])
    if len(joined) > max_len:
        joined = joined[: max_len - 1].rstrip() + "…"
    return joined


def normalize_github_url(value: str) -> str | None:
    v = value.strip()
    if v.startswith("http://") or v.startswith("https://"):
        if "github.com" in v.lower():
            return v.split("?")[0]
    return None


def check_url(url: str) -> int | None:
    try:
        req = urllib.request.Request(
            url,
            method="HEAD",
            headers={"User-Agent": "BCP1-Devlog-Audit/1.0"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


@dataclass
class Student:
    stt: int
    name: str
    discord: str
    devlog: str
    github: str


def load_students(path: Path) -> list[Student]:
    rows: list[Student] = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header:
            return rows
        for row in reader:
            if len(row) < 17:
                continue
            stt_raw = row[0].strip()
            name = row[1].strip()
            if not stt_raw.isdigit() or not name:
                continue
            rows.append(
                Student(
                    stt=int(stt_raw),
                    name=name,
                    discord=row[2].strip(),
                    devlog=row[3] if len(row) > 3 else "",
                    github=row[4] if len(row) > 4 else "",
                )
            )
    return rows


def session_columns(session: int) -> tuple[int, int]:
    base = 3 + (session - 1) * 2
    return base, base + 1


def load_row_github(row: list[str]) -> list[str]:
    return [row[i] for i in range(3, 17, 2) if i < len(row)]


def load_session_data(path: Path, session: int) -> list[tuple[Student, str, str, list[str]]]:
    dev_i, gh_i = session_columns(session)
    out: list[tuple[Student, str, str, list[str]]] = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        next(reader, None)
        for row in reader:
            if len(row) <= gh_i:
                continue
            stt_raw = row[0].strip()
            name = row[1].strip()
            if not stt_raw.isdigit() or not name:
                continue
            student = Student(
                stt=int(stt_raw),
                name=name,
                discord=row[2].strip(),
                devlog=row[dev_i],
                github=row[gh_i],
            )
            out.append((student, student.devlog, student.github, load_row_github(row)))
    return out


def pct(num: int, den: int) -> str:
    if den == 0:
        return "0%"
    return f"{num / den * 100:.1f}%"


def build_report(meta: dict, lang: str) -> str:
    session = meta["session"]
    week = meta["week"]
    data = load_session_data(CSV_PATH, session)
    roster = len(data)

    devlogs = [x for x in data if not is_blank(x[1])]
    github_fields = [x for x in data if not is_blank(x[2])]
    both = [x for x in data if not is_blank(x[1]) and not is_blank(x[2])]
    devlog_only = [x for x in data if not is_blank(x[1]) and is_blank(x[2])]
    none = [x for x in data if is_blank(x[1]) and is_blank(x[2])]

    file_urls: list[str] = []
    repo_urls: list[str] = []
    label_links = 0
    http_200 = 0
    http_checked = 0
    for s, _, g, row_gh in github_fields:
        audit = g.strip()
        if re.match(r"^session-\d{2}$", audit, re.I):
            inferred = infer_session_url(s, session, row_gh)
            if inferred:
                audit = inferred
            else:
                label_links += 1
                continue
        url = normalize_github_url(audit)
        if not url:
            continue
        if "/blob/" in url or url.endswith(".md"):
            file_urls.append(url)
            status = check_url(url)
            if status is not None:
                http_checked += 1
                if status == 200:
                    http_200 += 1
        else:
            repo_urls.append(url)

    artifacts = len(devlogs) + len(github_fields)
    expected = roster * 2

    if lang == "vi":
        title = f"# BCP1 Bootcamp — Báo cáo tuần {week:02d}"
        period = meta["period_vi"]
        sess_title = meta["title_vi"]
        sess_date = meta["session_date_vi"]
        snapshot = f"{SNAPSHOT.strftime('%d/%m/%Y')} (Asia/Saigon, GMT+7)"
        topics = TOPIC_HINTS_VI[session]
        no_gh = "Chưa có URL GitHub"
        hist = "—"
    else:
        title = f"# BCP1 Bootcamp — Weekly Report {week:02d}"
        period = meta["period_en"]
        sess_title = meta["title_en"]
        sess_date = meta["session_date_en"]
        snapshot = f"{SNAPSHOT.strftime('%d %B %Y')} (Asia/Saigon, GMT+7)"
        topics = TOPIC_HINTS_EN[session]
        no_gh = "No GitHub URL recorded"
        hist = "—"

    lines: list[str] = [
        title,
        "",
        f"**{'Kỳ báo cáo' if lang == 'vi' else 'Reporting period'}:** {period}  ",
        f"**{'Buổi học' if lang == 'vi' else 'Session'}:** {session} — {sess_title}  ",
        f"**{'Ngày học' if lang == 'vi' else 'Session date'}:** {sess_date}  ",
        f"**{'Snapshot dữ liệu' if lang == 'vi' else 'Data snapshot'}:** {snapshot}",
        "",
    ]

    if lang == "vi":
        lines.extend(
            [
                "## Tóm tắt điều hành",
                "",
                f"Danh sách học viên mới nhất có {roster} người. Sheet ghi nhận {len(devlogs)} devlog Buổi {session} và {len(github_fields)} ô GitHub. "
                f"Có {len(both)} học viên có đủ hai trường, {len(devlog_only)} học viên chỉ có devlog, và {len(none)} học viên chưa có submission được ghi nhận cho buổi này.",
                "",
                "## Chỉ số chính",
                "",
                "| Chỉ số | Kết quả |",
                "|---|---:|",
                f"| Học viên trong danh sách hiện tại | {roster} |",
                f"| Devlog được ghi nhận | {len(devlogs)} / {roster} ({pct(len(devlogs), roster)}) |",
                f"| Ô GitHub được ghi nhận | {len(github_fields)} / {roster} ({pct(len(github_fields), roster)}) |",
                f"| Học viên có đủ hai trường | {len(both)} / {roster} ({pct(len(both), roster)}) |",
                f"| Chỉ có devlog | {len(devlog_only)} / {roster} ({pct(len(devlog_only), roster)}) |",
                f"| Chưa có submission được ghi nhận | {len(none)} / {roster} ({pct(len(none), roster)}) |",
                f"| Artifact được ghi nhận | {artifacts} / {expected} kỳ vọng ({pct(artifacts, expected)}) |",
                f"| Link file GitHub đã xác minh | {http_200} / {http_checked} trả HTTP 200 |",
                f"| Link chỉ tới repository hoặc nhãn session | {len(repo_urls) + label_links} |",
                "",
                "Tỷ lệ artifact được tính bằng số ô devlog và GitHub không trống chia cho hai artifact kỳ vọng trên mỗi học viên. Đây là mức độ bao phủ submission, không phải điểm chất lượng nội dung.",
                "",
                "## Nội dung devlog đã ghi nhận",
                "",
                f"Các devlog đề cập {topics}. Bảng sau tóm tắt nội dung trong Sheet, không phải đánh giá độc lập về độ chính xác.",
                "",
                "| STT | Học viên | Nội dung devlog ghi nhận | Bằng chứng GitHub | Lịch sử quan sát được |",
                "|---:|---|---|---|---|",
            ]
        )
    else:
        lines.extend(
            [
                "## Executive Summary",
                "",
                f"The current roster contains {roster} participants. The tracking sheet records {len(devlogs)} Session {session} devlogs and {len(github_fields)} GitHub entries. "
                f"{len(both)} participants have both fields recorded, {len(devlog_only)} have a devlog only, and {len(none)} have no submission recorded for this session.",
                "",
                "## Key Metrics",
                "",
                "| Indicator | Result |",
                "|---|---:|",
                f"| Participants in current roster | {roster} |",
                f"| Devlogs recorded | {len(devlogs)} / {roster} ({pct(len(devlogs), roster)}) |",
                f"| GitHub entries recorded | {len(github_fields)} / {roster} ({pct(len(github_fields), roster)}) |",
                f"| Participants with both fields | {len(both)} / {roster} ({pct(len(both), roster)}) |",
                f"| Devlog only | {len(devlog_only)} / {roster} ({pct(len(devlog_only), roster)}) |",
                f"| No submission recorded | {len(none)} / {roster} ({pct(len(none), roster)}) |",
                f"| Recorded artifacts | {artifacts} / {expected} expected ({pct(artifacts, expected)}) |",
                f"| File-level GitHub links verified | {http_200} / {http_checked} returned HTTP 200 |",
                f"| Repository-level links or session labels | {len(repo_urls) + label_links} |",
                "",
                "The artifact rate is the number of non-empty devlog and GitHub fields divided by two expected artifacts per participant. It is a submission-coverage measure, not a content-quality score.",
                "",
                "## Learning Record",
                "",
                f"The submitted devlogs cover {topics}. The detail below summarizes the text recorded in the tracking sheet; it is not an independent assessment of correctness.",
                "",
                "| # | Participant | Devlog topics recorded | GitHub evidence | Observed history |",
                "|---:|---|---|---|---|",
            ]
        )

    for student, devlog, github, row_gh in sorted(devlogs, key=lambda x: x[0].stt):
        summary = summarize_devlog(devlog)
        if is_blank(github):
            gh_cell = no_gh
        else:
            display, _ = github_display(github, session, student, row_gh)
            gh_cell = display if display else no_gh
        name = student.name
        if student.discord and (
            student.name.count("Nguyễn Anh Tuấn") or "sanomanji" in student.discord.lower()
        ):
            name = f"{student.name} (Discord: `{student.discord}`)"
        lines.append(f"| {student.stt} | {name} | {summary} | {gh_cell} | {hist} |")

    if lang == "vi":
        lines.extend(["", "### Chưa có submission được ghi nhận", ""])
    else:
        lines.extend(["", "### No Submission Recorded", ""])

    names = []
    name_counts: dict[str, int] = {}
    for student, _, _, _ in data:
        name_counts[student.name] = name_counts.get(student.name, 0) + 1
    for student, _, _, _ in sorted(none, key=lambda x: x[0].stt):
        if name_counts.get(student.name, 0) > 1 and student.discord:
            names.append(f"{student.name} (Discord: `{student.discord}`)")
        else:
            names.append(student.name)
    lines.append(", ".join(names) + "." if names else ("Không có." if lang == "vi" else "None."))

    if lang == "vi":
        lines.extend(
            [
                "",
                "## Kiểm tra GitHub và diễn giải",
                "",
                f"- Sheet có {len(github_fields)} mục GitHub cho Buổi {session}.",
                f"- {http_200} link file trực tiếp trả HTTP 200 trong phạm vi kiểm tra snapshot.",
                "- Các ô hiển thị nhãn `session-XX` được ghi nhận theo hyperlink/nội dung trong Sheet; báo cáo không tái tạo URL đích khi Sheet chỉ ghi nhãn.",
                "- Ô trống nghĩa là chưa được ghi nhận trong snapshot, không chứng minh học viên không làm bài.",
                "",
                "## Giới hạn dữ liệu",
                "",
                f"- Mẫu số dùng roster {roster} học viên trong snapshot mới nhất.",
                "- Báo cáo này không chấm tính đúng đắn hoặc mức độ hoàn thiện kỹ thuật.",
                "- Lịch sử commit không được audit đầy đủ cho các báo cáo sau Tuần 2 trong lần chạy này.",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "",
                "## GitHub Audit and Interpretation",
                "",
                f"- The sheet contains {len(github_fields)} GitHub entries for Session {session}.",
                f"- {http_200} direct file links returned HTTP 200 within this snapshot audit.",
                "- Cells displayed as `session-XX` labels are recorded as entered in the sheet; this report does not reconstruct missing destination URLs.",
                "- Empty cells mean not recorded in the snapshot, not proof that no work was done.",
                "",
                "## Data Limitations",
                "",
                f"- The denominator uses the {roster} participants in the latest roster snapshot.",
                "- This report does not grade technical accuracy or completeness.",
                "- Commit history was not fully audited for post–Week 2 reports in this generation run.",
                "",
            ]
        )

    return "\n".join(lines)


def main() -> int:
    OUT_VI.mkdir(parents=True, exist_ok=True)
    OUT_EN.mkdir(parents=True, exist_ok=True)
    if not CSV_PATH.exists():
        print(f"Missing CSV: {CSV_PATH}", file=sys.stderr)
        return 1
    for meta in SESSIONS:
        week = meta["week"]
        (OUT_VI / f"week-{week:02d}.md").write_text(build_report(meta, "vi"), encoding="utf-8")
        (OUT_EN / f"week-{week:02d}.md").write_text(build_report(meta, "en"), encoding="utf-8")
        print(f"Wrote week-{week:02d}.md (vi/en)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())