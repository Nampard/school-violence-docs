# -*- coding: utf-8 -*-
"""만들어진 hwpx를 다시 읽어 검수표를 낸다 (kordoc 없이 lxml만 사용).
사용법: python check_case.py <출력폴더 또는 hwpx 파일들...> [--json]

서류마다: 채운 칸 / 빈칸, 자유서술 칸 글자 수, 사안번호 표기, 남은 플레이스홀더(양식 예시)를 보여 주고,
끝에 서류들 사이에서 사안번호가 일치하는지 알려 준다. 눈으로 다시 읽어 대조하는 일을 줄이기 위한 것이다.
빈칸은 오류가 아니다 — 모르는 값은 비워 두는 것이 원칙이고, 이 표는 '한글에서 채울 자리'의 목록이다.
"""
import sys, re, json, zipfile
from pathlib import Path
from lxml import etree
import hwpx_lib as H

q = H.q
RE_SANO = re.compile(r"[가-힣A-Za-z○◯]*[ ]?-?20[\d○◯]{2}-[ ]*[\dO○◯]*[ ]*호?")
RE_SANO_OK = re.compile(r"^[^\s○◯]+-20\d{2}-\d+호$")
RE_GIAN_PH = re.compile(r"[◯○0]{2,5}\s*(?:고등학교|중학교|초등학교|학교|고|중|초)\s*-\s*0{4,5}\s*\(")
MIN_REPORT = 500


def txt(el):
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def cell(t, r, c):
    return txt(H.cell_by_addr(t, r, c))


def row_value(t, label):
    """첫 칸 글자가 label로 시작하는 행의 마지막 칸 글자."""
    for tr in t.findall(q("tr")):
        tcs = tr.findall(q("tc"))
        if tcs and txt(tcs[0]).replace(" ", "").startswith(label.replace(" ", "")):
            return txt(tcs[-1])
    return None


def classify(flat):
    if "전담기구 심의결과 보고서" in flat and "심의내용" in flat: return "전담기구 보고서"
    if "동의서" in flat and "(인)" in flat: return "동의서"
    if "관계회복" in flat: return "결과 보고서"
    if "접수·인지 경로" in flat: return "사안접수 보고서"
    if "1. 관련" in flat: return "공문"
    return "기타"


def inspect(path):
    root = etree.fromstring(zipfile.ZipFile(path).read("Contents/section0.xml"))
    # 문단 단위로 줄을 나눈다. 통째로 이어 붙이면 표의 옆 칸 글자가 붙어 사안번호를 잘못 읽는다.
    flat = "\n".join(x for x in (re.sub(r"\s+", " ", H.para_text(p)).strip() for p in root.iter(q("p"))) if x)
    kind = classify(flat)
    tb = H.tables(root)
    f = {}            # 칸 이름 → 값("" = 빈칸)
    narr = {}         # 자유서술 칸 → 글자 수
    notes = []

    if kind == "사안접수 보고서":
        m, n = tb[1], tb[2]
        for name, (r, c) in {"접수일시": (3, 1), "신고자": (4, 1), "접수경로": (4, 11), "교감 성명": (1, 8), "교감 전화": (2, 8),
                             "담당자 성명": (1, 14), "담당자 전화": (2, 14), "제2호 조치": (7, 1)}.items():
            f[name] = cell(m, r, c)
        f["접수자"] = cell(m, 5, 1).replace("(학교폭력담당교사)", "").strip()
        f["조사관 배정요청 체크"] = "■" if "■" in cell(m, 6, 1) else ""
        f["즉시분리"] = "■" if "■" in cell(m, 9, 1) + cell(m, 9, 7) else ""
        nr = n.findall(q("tr"))
        for i, name in enumerate(["사실확인 관련학생", "사실확인 일시", "사실확인 장소", "사실확인 내용"]):
            f[name] = txt(nr[i].findall(q("tc"))[1])
        f["피해유형 체크"] = "■" if "■" in txt(nr[4]) else ""
        names = [txt(tr.findall(q("tc"))[2]) for tr in m.findall(q("tr")) if "가해관련" in txt(tr) and "탈북학생" in txt(tr)]
        f["관련학생"] = f"{sum(1 for x in names if x)}명" if any(names) else ""
        narr["사실확인 내용"] = len(f["사실확인 내용"])
    elif kind == "전담기구 보고서":
        ps = [txt(p) for p in root.iter(q("p")) if p.find(f".//{q('tbl')}") is None]
        def after(key):
            return next((p.split(":", 1)[1].strip() for p in ps if key in p.replace(" ", "") and ":" in p), "")
        f["일시"] = "" if re.search(r"년\s+월\s+일", flat) else after("일시")
        f["장소"] = after("장소"); f["참석자"] = after("참석자")
        seen, bul = "", {"조사": "", "결정": ""}
        for p in ps:
            if "사안 조사 내용" in p: seen = "조사"
            elif "결정사항" in p: seen = "결정"
            elif p.startswith("•") and seen and not bul[seen]: bul[seen] = p[1:].strip() or " "
        f["조사내용"] = bul["조사"].strip(); f["결정사항"] = bul["결정"].strip()
        rs = tb[1].findall(q("tr"))
        req = [txt(rs[1].findall(q("tc"))[2])] + [txt(rs[i].findall(q("tc"))[1]) for i in (2, 3, 4)]
        f["4요건 O/X"] = " ".join(x or "_" for x in req) if any(req) else ""
        if any(req) and not all(req): notes.append("4요건 중 빈 칸 있음")
        f["동의서 제출 여부"] = txt(rs[6].findall(q("tc"))[1])
        narr["조사내용"] = len(f["조사내용"])
    elif kind == "결과 보고서":
        t = tb[0]
        f["사안 조사 내용"] = row_value(t, "사안 조사 내용") or ""
        names = []
        for tr in t.findall(q("tr")):
            tcs = tr.findall(q("tc"))
            if "사안 조사" in txt(tr): break          # 학생 칸은 '사안 조사 내용' 행 앞까지
            if len(tcs) == 4 and "소속학교" not in txt(tr): names.append(txt(tcs[2]))
        f["관련학생"] = f"{sum(1 for x in names if x)}명" if any(names) else ""
        f["분기 체크"] = "종결" if re.search(r"종결\s*\( O \)", flat) else "자체해결" if re.search(r"자체해결\s*사안\s*\( O \)", flat) else ""
        if f["분기 체크"] == "종결":
            marks = [i for i in (1, 2, 3) if (row_value(t, f"{i}.") or "") == "O"]
            f["종결 사유 항목"] = ",".join(map(str, marks))
        f["관계회복 프로그램"] = row_value(t, "관계회복") or ""
        f["보고일자"] = "" if re.search(r"\d{4}년\s+월\s+일", flat) else "기입됨"
        narr["사안 조사 내용"] = len(f["사안 조사 내용"])
    elif kind == "동의서":
        t = tb[1]
        f["사안 조사 내용"] = row_value(t, "사안 조사 내용") or ""
        names = [cell(t, r, 3) for r in (2, 4, 6) if H.cell_by_addr(t, r, 3) is not None and H.cell_by_addr(t, r, 1) is not None]
        f["관련학생"] = f"{sum(1 for x in names if x)}명" if any(names) else ""
        m = re.search(r"관련학생:\s*(.*?)\s*\(인\)", flat)
        f["서명자 이름"] = m.group(1) if m else ""
        f["서명일"] = "" if re.search(r"\d{4}년\s+월\s+일", flat) else "기입됨"
        narr["사안 조사 내용(완곡, 500자 내외)"] = len(f["사안 조사 내용"])
    elif kind == "공문":
        head = flat[:60]
        kind = "공문·" + ("접수" if "사안접수 보고" in head else "개최" if "심의 개최" in head else "심의결과" if "심의 결과 보고" in head
                         else "심의위 요청" if "심의위원회 개최 요청" in head else "종결" if "종결 결과 보고" in head else "자체해결")
        g = len(RE_GIAN_PH.findall(flat))
        if "관련" in flat and kind != "공문·접수":
            f["관련 기안번호"] = "" if g else "기입됨"
            if g: notes.append(f"관련 기안번호 {g}곳은 NEIS 기안 뒤 채움")
        if kind == "공문·개최":
            ps = [txt(p) for p in root.iter(q("p"))]
            for name, key in (("일시", "가. 일시:"), ("장소", "나. 장소:")):
                v = next((p.split(key, 1)[1].strip() for p in ps if key in p), "")
                f[name] = "" if re.search(r"[○◯]|00\.00", v) else v
            f["위원 명단"] = "" if re.search(r"\b0{3}\b", flat) else "기입됨"
        if kind == "공문·심의위 요청" and tb:
            rows = tb[0].findall(q("tr"))[1:]
            f["관련학생 표"] = f"{sum(1 for tr in rows if txt(tr.findall(q('tc'))[3]))}명" if any(txt(tr) for tr in rows) else ""
            f["생년월일"] = "기입됨" if rows and all(txt(tr.findall(q("tc"))[4]) for tr in rows) else ""

    # 사안번호 표기
    sanos = sorted({re.sub(r"\s+", " ", s).strip() for s in RE_SANO.findall(flat) if re.search(r"20[\d○◯]{2}-", s)})
    bad = [s for s in sanos if not RE_SANO_OK.match(s)]
    if bad: notes.append("사안번호 미완성/다른 표기: " + ", ".join(bad))
    # 남은 플레이스홀더(양식 예시)
    rest = re.sub(RE_GIAN_PH.pattern + r"[^)]*\)", "", flat)   # 안 채운 기안번호 자리는 위에서 따로 알렸다
    for pat, name in ((r"OO고|OO학교", "학교명 미입력(OO고)"), (r"사안\s*번호\s*기입", "'사안 번호 기입' 문구"),
                      (r"[○◯]{2,}", "○○ 예시 글자")):
        if re.search(pat, rest): notes.append(name)
    for k, n in narr.items():
        if "완곡" in k:
            if n > 650: notes.append(f"동의서 사안내용 {n}자 — 500자 내외 권장")
        elif 0 < n < MIN_REPORT: notes.append(f"{k} {n}자 — 최소 {MIN_REPORT}자 권장")
    return {"파일": Path(path).name, "종류": kind, "사안번호": [s for s in sanos if s not in bad],
            "채움": [k for k, v in f.items() if v], "빈칸": [k for k, v in f.items() if not v],
            "값": f, "자유서술": narr, "확인": notes}


def report(paths, as_json=False):
    files = []
    for p in paths:
        p = Path(p)
        files += sorted(p.glob("*.hwpx")) if p.is_dir() else [p]
    rows = [inspect(str(p)) for p in files]
    all_sano = sorted({s for r in rows for s in r["사안번호"]})
    verdict = ("일치: " + all_sano[0]) if len(all_sano) == 1 else ("사안번호 없음" if not all_sano else "불일치: " + ", ".join(all_sano))
    if as_json:
        print(json.dumps({"서류": rows, "사안번호": verdict}, ensure_ascii=False, indent=1)); return rows
    print("| 파일 | 종류 | 채운 칸 | 빈칸 (한글에서 채울 자리) | 자유서술 글자 수 | 확인할 것 |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        narr = ", ".join(f"{k} {v}자" for k, v in r["자유서술"].items()) or "-"
        print(f"| {r['파일']} | {r['종류']} | {', '.join(r['채움']) or '-'} | {', '.join(r['빈칸']) or '-'} | {narr} | {'; '.join(r['확인']) or '-'} |")
    print(f"\n사안번호 — {verdict}")
    return rows


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--json"]
    if not args:
        sys.exit(__doc__)
    report(args, "--json" in sys.argv)
