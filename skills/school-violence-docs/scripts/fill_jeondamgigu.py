# -*- coding: utf-8 -*-
"""
전담기구 심의결과 보고서 채우기 (자유서술형 + 4요건 O/X 표).
사용법: python fill_jeondamgigu.py <빈양식.hwpx> <data.json> <출력.hwpx>

data.json (모르는 값은 생략/"" → 빈칸):
{
  "사안번호": "5",
  "학교명": "○○고등학교", "학교약칭": "○○고",   # (선택) 없으면 'OO고등학교'/'OO고' 유지
  "일시": "2026년 6월 15일 (월요일) 13:00",
  "장소": "본관 1층 회의실",          # 양식엔 비어 있음. 없으면 빈칸
  "참석자": "교감, 학생생활안전부장, 학부모위원 3명",
  "조사내용": "본 사안은 ... 자체해결 4요건 충족함.",
  "요건": ["O","O","O","O"],          # 1~4 해당여부. 모르면 [] 또는 "" 항목
  "동의": "O (자체해결 동의)",          # 동의서 제출 여부
  "결정": "... 학교장 자체해결로 결정함."
}
※ 공동학폭이면 전담기구는 각 학교가 각자 운영 → 자교 기준(일시·참석자)으로 작성.
"""
import sys, json
from lxml import etree
import hwpx_lib as H

def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def main(template, data_path, out_path):
    d = H.load_data(data_path)
    workdir, sec, tree, root = H.load(template)
    tbls = H.tables(root)
    t1 = tbls[1]   # 4요건 표
    rows = t1.findall(H.q('tr'))
    yogeon_cells = [rows[1].findall(H.q('tc'))[2], rows[2].findall(H.q('tc'))[1],
                    rows[3].findall(H.q('tc'))[1], rows[4].findall(H.q('tc'))[1]]
    for cell, val in zip(yogeon_cells, d.get("요건", [])):
        if val:
            H.set_cell(cell, val)
    if d.get("동의"):
        H.set_cell(rows[6].findall(H.q('tc'))[1], d["동의"])

    # 장소: 양식에는 비어 있다. 주면 '2. 장    소 :' 뒤 run에 넣는다(개최 공문과 같은 값을 쓸 것).
    if d.get("장소"):
        for p in root.iter(H.q("p")):
            if "장    소" in H.para_text(p):
                runs = p.findall(H.q("run"))
                for t in runs[-1].findall(H.q("t")):
                    runs[-1].remove(t)
                etree.SubElement(runs[-1], H.q("t")).text = d["장소"]
                break

    # 조사내용을 채우면 그 아래 손글씨용 빈 줄을 걷어낸다(1줄만 남김).
    # 그대로 두면 채운 글 + 빈 줄 13개가 겹쳐 4요건 표가 2쪽으로 밀린다.
    if d.get("조사내용"):
        for tc in tbls[0].findall(f"{H.q('tr')}/{H.q('tc')}"):
            ps = tc.findall(f"{H.q('subList')}/{H.q('p')}")
            idx = next((i for i, p in enumerate(ps) if H.para_text(p).strip() == "•"), None)
            if idx is None or not any("심의내용" in H.para_text(p) for p in ps):
                continue
            blanks = []
            for p in ps[idx + 1:]:
                if H.para_text(p).strip() or p.find(f".//{H.q('tbl')}") is not None:
                    break
                blanks.append(p)
            for p in blanks[1:]:
                p.getparent().remove(p)
            break

    repls = []
    if d.get("사안번호"):
        yr = str(d.get("사안연도", "2026"))   # 사안번호 연도(기본 2026). 작년 이월 사안 등은 "2025" 지정
        # 표기는 전 서류 공통 'OO고-2026-N호'. 학교약칭(OO고)은 아래 apply_school이 바꾼다.
        repls.append(("-2026- 호", f"-{yr}-{d['사안번호']}호"))
        repls.append(("OO고-2026-  호에", f"OO고-{yr}-{d['사안번호']}호에"))
    if d.get("일시"):
        repls.append(("2026년   월   일 (  요일)", esc(d["일시"])))
    if d.get("참석자"):
        repls.append(("3. 참 석 자 : ", f"3. 참 석 자 : {esc(d['참석자'])}  "))
    if d.get("조사내용"):
        repls.append(("<hp:t>  • </hp:t>", f"<hp:t>  • {esc(d['조사내용'])}</hp:t>"))
    if d.get("결정"):
        repls.append(("<hp:t> • </hp:t>", f"<hp:t> • {esc(d['결정'])}</hp:t>"))

    # 분량 안전망: '조사내용'은 최소 500자 권장(결정사항은 예외라 제외)
    if d.get("조사내용") and len(d["조사내용"]) < 500:
        H.warn(f"⚠️ '조사내용'이 {len(d['조사내용'])}자로 500자 미만 — 사실관계를 더 확인해 보강 권장")

    body = H.replace_text(tree, repls).decode("utf-8")
    body = H.apply_school(body, d)
    body = H.reflow_paragraphs(body)   # 캐시된 줄 레이아웃 제거 → 글자 겹침 방지
    H.write_section(sec, body.encode("utf-8"))
    H.save(workdir, template, out_path)
    print("saved", out_path)

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
