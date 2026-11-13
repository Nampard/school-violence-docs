# -*- coding: utf-8 -*-
"""사안 하나의 JSON과 분기를 받아 붙임 서류와 공문을 한 번에 만든다.
사용법: python build_case.py <case.json> --branch <접수|자체해결|종결|심의위> [--out <폴더>] [--no-check]

왜 필요한가: 필러를 하나씩 부르면 서류마다 data.json을 따로 만들어야 해서(자체해결이면 7개),
사안번호·학생 인적사항·장소 같은 값이 서류 사이에서 어긋나기 쉽다. 여기서는 사안 JSON 하나만 쓰고
서류별 표기(학년/반 형식, 기안번호 배치 등)는 스크립트가 맞춘다.

분기별 생성물 (출력 폴더 기본값: ./output/<사안번호>/)
  접수     사안접수_보고서 · 공문_접수
  자체해결  전담기구_심의결과_보고서 · 자체해결_결과_보고서 · 자체해결_동의서 · 공문_개최/결과/자체해결내부/자체해결청
  종결     전담기구_심의결과_보고서 · 종결_결과_보고서 · 종결_동의서 · 공문_개최/결과/종결내부/종결청
  심의위   전담기구_심의결과_보고서 · 공문_개최/결과/심의위
공문은 hwpx와 함께 NEIS 붙여넣기용 글을 <이름>_NEIS.txt로 저장한다.
동의서는 피해관련 학생이 여럿이면 학생마다 1부씩(자체해결_동의서_<이름>.hwpx) 만들고, 내부결재 공문의 붙임 부수도 맞춘다.

case.json (모르는 값은 키를 빼거나 "" → 그 칸은 빈칸. 스크립트는 값을 지어내지 않는다)
{
  "학교명": "○○고등학교", "학교약칭": "○○고",
  "사안번호": "3", "사안연도": "2026",
  "교육지원청": "○○",                       # 심의위 공문 제목에 쓰임
  "학생": [
    {"구분": "피해관련", "학년": "1", "반": "3", "번호": "17", "성명": "홍길동", "성별": "남",
     "생년월일": "2010.00.00.", "보호자": "", "보호자통보": "", "학생선수": false,
     "비고": ["특수교육대상자"]},           # 구분은 "가해관련"/"피해관련" 또는 둘 다면 ["가해관련","피해관련"]
    {"구분": "가해관련", "학년": "1", "반": "3", "번호": "4", "성명": "김철수"}
  ],
  "접수": {                                  # 분기 '접수'에서 사용. fill_jeopsu.py의 키와 같다
    "접수일시": "", "신고자": "", "접수경로": "", "관련학교명": "",
    "교감": "", "교감전화": "", "담당자": "", "담당전화": "", "접수자": "",
    "가해학생2호조치": "", "즉시분리": {"여부": "미시행", "사유항목": 2},
    "사실확인": {"관련학생": "", "일시": "", "장소": "", "내용": "", "유형": ["폭행"]}
  },
  "전담기구": {
    "일시": "2026년 9월 8일 (화요일) 14:00",  # 보고서 표기. 개최 공문에는 '2026.9.8.(화) 14:00'으로 바꿔 넣는다
    "공문일시": "",                          # (선택) 개최 공문 표기를 직접 정하고 싶을 때
    "장소": "", "참석자": "", "위원": "",     # 참석자=보고서, 위원=개최 공문의 '대상'
    "조사내용": "", "요건": ["O","O","O","O"], "동의": "", "결정": ""
  },
  "결과": {"사안조사내용": "", "관계회복": "", "오인신고항목": 3},   # 사안조사내용을 비우면 전담기구 조사내용을 쓴다
  "동의서": {"사안내용": "", "서명자": ["홍길동"]},                 # 서명자를 비우면 피해관련 학생 전원
  "관련기안": {"접수": "", "개최": "", "결과": ""}                  # NEIS 기안 뒤에 생기는 번호. 없으면 공문에 빈 자리로 남는다
}
"""
import sys, json, re, argparse
from pathlib import Path
import hwpx_lib as H
import fill_jeopsu, fill_jeondamgigu, fill_result, fill_donguiseo, fill_gongmun

TPL = Path(__file__).resolve().parent.parent / "assets" / "templates"
BRANCHES = ("접수", "자체해결", "종결", "심의위")
KNOWN = {"학교명", "학교약칭", "사안번호", "사안연도", "교육지원청", "학생", "접수", "전담기구", "결과", "동의서", "관련기안"}


def roles(st):
    g = st.get("구분") or []
    g = [g] if isinstance(g, str) else list(g)
    return ("피해" in "".join(g), "가해" in "".join(g))


def join(parts, sep):
    return sep.join(str(p) for p in parts if p not in (None, ""))


def gongmun_ilsi(jd):
    """보고서 표기 '2026년 9월 8일 (화요일) 14:00' → 공문 표기 '2026.9.8.(화) 14:00'. 모양이 다르면 그대로 쓴다."""
    if jd.get("공문일시"):
        return jd["공문일시"]
    s = jd.get("일시", "")
    m = re.match(r"\s*(\d{4})년\s*(\d+)월\s*(\d+)일\s*\((.)요일\)\s*(.*)", s)
    return f"{m.group(1)}.{m.group(2)}.{m.group(3)}.({m.group(4)}) {m.group(5)}".strip() if m else s


def main(argv=None):
    ap = argparse.ArgumentParser(description="학교폭력 사안 서류·공문 일괄 생성")
    ap.add_argument("case"); ap.add_argument("--branch", required=True, choices=BRANCHES)
    ap.add_argument("--out"); ap.add_argument("--no-check", action="store_true")
    a = ap.parse_args(argv)

    c = json.load(open(a.case, encoding="utf-8"))
    for k in c:
        if k not in KNOWN:
            H.warn(f"⚠️ 알 수 없는 키 '{k}' — 무시됨(오타인지 확인). 쓸 수 있는 키: {sorted(KNOWN)}")

    common = {k: c[k] for k in ("학교명", "학교약칭", "사안번호", "사안연도") if c.get(k)}
    sano = f"{c.get('학교약칭', 'OO고')}-{c.get('사안연도', '2026')}-{c['사안번호']}호" if c.get("사안번호") else ""
    out = Path(a.out) if a.out else Path.cwd() / "output" / (sano or "사안번호_미정")
    out.mkdir(parents=True, exist_ok=True)
    students = c.get("학생", [])
    school = c.get("학교명", "")
    gian = c.get("관련기안", {})
    made = []

    def run(mod, tpl, data, name, **kw):
        path = out / name
        mod.main(str(TPL / tpl), data, str(path), **kw)
        made.append(path)

    def gongmun(kind, refs, **extra):
        data = dict(common, 종류=kind, 관련기안=[gian.get(r, "") for r in refs], **extra)
        run(fill_gongmun, "공문_빈양식.hwpx", data, f"공문_{kind}.hwpx", neis_out=str(out / f"공문_{kind}_NEIS.txt"))

    if a.branch == "접수":
        rows = []
        for st in students:
            pi, ga = roles(st)
            rows.append({"학교": st.get("학교", school), "학번": join([st.get("학년"), st.get("반")], "-"),
                         "성명": st.get("성명", ""), "성별": st.get("성별", ""), "보호자통보": st.get("보호자통보", ""),
                         "비고": (["가해관련"] if ga else []) + (["피해관련"] if pi else []) + list(st.get("비고", []))})
        run(fill_jeopsu, "사안접수_빈양식.hwpx", dict(common, **c.get("접수", {}), 학생=rows), "사안접수_보고서.hwpx")
        gongmun("접수", [])
    else:
        jd = c.get("전담기구", {})
        run(fill_jeondamgigu, "전담기구심의_빈양식.hwpx",
            dict(common, **{k: jd[k] for k in ("일시", "장소", "참석자", "조사내용", "요건", "동의", "결정") if jd.get(k)}),
            "전담기구_심의결과_보고서.hwpx")
        gongmun("개최", ["접수"], 일시=gongmun_ilsi(jd), 장소=jd.get("장소", ""), 위원=jd.get("위원", ""))
        gongmun("결과", ["개최"])

        if a.branch in ("자체해결", "종결"):
            res = c.get("결과", {})
            rdata = dict(common, mode=a.branch, 사안조사내용=res.get("사안조사내용") or jd.get("조사내용", ""),
                         관계회복=res.get("관계회복", ""),
                         학생=[{"학교": st.get("학교", school), "학년반번호": join([st.get("학년"), st.get("반"), st.get("번호")], "/"),
                               "성명": st.get("성명", ""), "보호자": st.get("보호자", "")} for st in students])
            if a.branch == "종결" and res.get("오인신고항목"):
                rdata["오인신고항목"] = res["오인신고항목"]
            run(fill_result, "자체해결종결_빈양식.hwpx", rdata, f"{a.branch}_결과_보고서.hwpx")

            dg = c.get("동의서", {})
            signers = dg.get("서명자") or [st.get("성명") for st in students if roles(st)[0] and st.get("성명")]
            ddata = dict(common, 종류=a.branch, 사안내용=dg.get("사안내용", ""),
                         학생=[{"소속학교": st.get("학교", school), "학년반": join([st.get("학년"), st.get("반")], "/"),
                               "성명": st.get("성명", "")} for st in students])
            tpl = f"{a.branch}동의서_빈양식.hwpx"
            if len(signers) > 1:
                for s in signers:
                    run(fill_donguiseo, tpl, dict(ddata, 서명자=s), f"{a.branch}_동의서_{s}.hwpx")
            else:
                run(fill_donguiseo, tpl, dict(ddata, 서명자=signers[0]) if signers else ddata, f"{a.branch}_동의서.hwpx")
            extra = {"동의서부수": len(signers)} if len(signers) > 1 else {}
            gongmun(f"{a.branch}내부", ["접수", "결과"], **extra)
            gongmun(f"{a.branch}청", ["접수", "결과"])
        else:   # 심의위
            rows = []
            for st in students:
                pi, ga = roles(st)
                rows.append({"구분": "피해·가해관련 학생" if pi and ga else "피해관련 학생" if pi else "가해관련 학생" if ga else "",
                             "소속학교": st.get("학교", school), "학년반": join([st.get("학년"), st.get("반")], "-"),
                             "이름": st.get("성명", ""), "생년월일": st.get("생년월일", ""), "사안번호": sano,
                             "학생선수": "○" if st.get("학생선수") else ""})
            gongmun("심의위", ["결과"], 교육지원청=c.get("교육지원청", ""), 학생=rows)

    print(f"완료: {a.branch} 분기 — {len(made)}건 → {out}")
    if not a.no_check:
        import check_case
        print()
        check_case.report([str(p) for p in made])


if __name__ == "__main__":
    main()
