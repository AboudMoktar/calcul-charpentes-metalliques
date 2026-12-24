"""Interpréteur de formules : comparé à un tableur indépendant (LibreOffice) sur un classeur synthétique."""

import openpyxl
import pytest
from conftest import SYNTHETIQUE, recalculer
from openpyxl.worksheet.formula import ArrayFormula

from charpente.domaine.erreurs import FormuleNonPriseEnCharge
from charpente.moteurs import classeur as cl
from charpente.moteurs import formules as fx
from charpente.moteurs.concordance import comparer_valeurs

FORMULES = """
-2^2 | 2^3^2 | 10%*50 | 1+2*3-4/8 | "a"&1.5&TRUE | -A1^2 | 7-3-2 | 2^-1 | (1+2)*3 | 1/3+1/3+1/3=1 | "abc"="ABC" | 5>"a"
SUM(A1:A6) | SUM(A:A)*0+SUM(A1:A6,10,"3") | AVERAGE(A1:A6) | MEDIAN(A1:A6) | MIN(A1:A6) | MAX(A1:A6,99) | PRODUCT(A1:A3)
COUNT(A1:B6) | COUNTA(A1:C8) | COUNTBLANK(A1:C8) | SMALL(A1:A6,2) | LARGE(A1:A6,2) | RANK(A2,A1:A6) | RANK(A2,A1:A6,1)
ROUND(2.5,0) | ROUND(-2.5,0) | ROUND(1.005,2) | ROUND(1234.567,-2) | ROUNDUP(1.21,1) | ROUNDUP(-1.21,1) | ROUNDDOWN(-1.29,1)
TRUNC(-3.7) | INT(-3.2) | MROUND(7.3,0.5) | CEILING(4.2,0.5) | FLOOR(4.2,0.5) | MOD(-7,3) | MOD(7,-3) | QUOTIENT(-7,2)
EVEN(3) | ODD(4) | EVEN(-1.5) | ODD(-2) | ABS(-4.2) | SIGN(-3) | SQRT(2) | EXP(1) | LN(10) | LOG(8,2) | LOG10(1000) | POWER(2,0.5)
SIN(1) | COS(1) | TAN(1) | ASIN(0.5) | ACOS(0.5) | ATAN(2) | ATAN2(1,2) | DEGREES(PI()) | RADIANS(180) | SINH(1) | COSH(1) | TANH(1)
IF(A1>2,"oui","non") | IF(A1>100,1) | IFERROR(1/0,"div") | IFERROR(A1,0) | IFERROR(VLOOKUP("zz",B1:C6,2,FALSE),-1) | ISERROR(1/0)
ISNA(MATCH("zz",B1:B6,0)) | ISBLANK(A7) | ISBLANK(A1) | ISNUMBER(A1) | ISNUMBER(B1) | ISTEXT(B1) | ISNUMBER(A7)
AND(A1>0,A2>0) | OR(A1>100,A2>100) | NOT(A1>0) | XOR(TRUE,TRUE,TRUE) | AND(A1:A6) | CHOOSE(2,"a","b","c")
VLOOKUP("b",B1:C6,2,FALSE) | VLOOKUP(4.5,A1:C6,3) | VLOOKUP(4.5,A1:C6,3,TRUE) | VLOOKUP(5,A1:C6,2,0) | HLOOKUP("k2",E1:G2,2,FALSE)
MATCH(4.5,A1:A6) | MATCH("c",B1:B6,0) | MATCH("c*",B1:B6,0) | MATCH(4,D1:D5,-1) | INDEX(C1:C6,3) | INDEX(A1:C6,2,3) | INDEX(E1:G1,2)
SUM(INDEX(A1:C6,0,3)) | LOOKUP(4.5,A1:A6,C1:C6) | LOOKUP(4.5,A1:C6) | INDEX(C1:C6,MATCH("d",B1:B6,0)) | INDEX(E1:G2,2,2)
SUMIF(A1:A6,">3") | SUMIF(B1:B6,"b",C1:C6) | SUMIF(A1:A6,A2,C1:C6) | SUMIFS(C1:C6,A1:A6,">1",A1:A6,"<=5") | COUNTIF(B1:B6,"c") | COUNTIF(A1:A6,"<>3")
COUNTIFS(A1:A6,">1",C1:C6,"<50") | AVERAGEIF(A1:A6,">3") | AVERAGEIFS(C1:C6,A1:A6,">3") | COUNTIF(B1:B8,"") | SUMPRODUCT(A1:A6,C1:C6)
SUMPRODUCT((A1:A6>2)*(C1:C6)) | SUMPRODUCT(--(A1:A6>2)) | SUMPRODUCT((A1:A6)^2) | SUMSQ(A1:A6)
CONCATENATE("x",A1,"y") | LEFT("abcdef",3) | RIGHT("abcdef",2) | MID("abcdef",2,3) | LEN("abc ") | UPPER("ab") | LOWER("AB") | TRIM("  a  b ")
FIND("c","abc") | SEARCH("C","abc") | SUBSTITUTE("aXbXc","X","-") | SUBSTITUTE("aXbXc","X","-",2) | REPT("ab",3) | EXACT("a","A") | VALUE("12.5")
ROW(B5) | COLUMN(C2) | ROWS(A1:B6) | COLUMNS(A1:C6) | ROW() | SUM(OFFSET(A1,1,0,3,1)) | OFFSET(A1,2,2) | INDIRECT("A3") | SUM(INDIRECT("A1:A3"))
SLOPE(C1:C6,A1:A6) | INTERCEPT(C1:C6,A1:A6) | FORECAST(3.3,C1:C6,A1:A6) | MDETERM(E4:F5) | SUM(MMULT(E4:F5,E4:F5)) | INDEX(MINVERSE(E4:F5),1,2)
Autre!A1*2 | 'Feuille à espace'!B2+1 | COEF*2 | SUM(ZONE) | N(TRUE) | N("a") | 1/0 | SQRT(-1) | "a"+1 | VLOOKUP("zz",B1:C6,2,FALSE) | A1:A6
A7+1 | A7&"x" | A7=0 | A7="" | IF(A7,1,2) | IF("",1,2) | 1E+3+2.5E-2 | {1,2,3} | SUM({1,2;3,4}) | INDEX({10,20,30},2) | "3"*2 | TRUE+1
ISEVEN(4) | ISODD(4) | FACT(5) | CEILING(-4.2,-1) | FLOOR(-4.2,-1) | LOG(100) | MAX(A7:A8) | IFERROR(INDEX(A1:A3,9),"hors") | NA()
"""


def _classeur(chemin):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "D"
    for i, li in enumerate([(1, "a", 10), (2, "b", 25), (3.5, "c", 31), (4, "d", 47), (5, "e", 52.5), (6, "c", 66)], 1):
        for j, v in enumerate(li, 1):
            ws.cell(i, j, v)
    for i, v in enumerate([9, 7, 5, 3, 1], 1):
        ws.cell(i, 4, v)
    for j, (a, b) in enumerate([("k1", 11), ("k2", 22), ("k3", 33)], 5):
        ws.cell(1, j, a)
        ws.cell(2, j, b)
    for li, co, v in [(4, 5, 2), (4, 6, 1), (5, 5, 5), (5, 6, 3)]:
        ws.cell(li, co, v)
    a = wb.create_sheet("Autre")
    a["A1"] = 21
    e = wb.create_sheet("Feuille à espace")
    e["B2"] = 41
    wb.defined_names["COEF"] = openpyxl.workbook.defined_name.DefinedName("COEF", attr_text="Autre!$A$1")
    wb.defined_names["ZONE"] = openpyxl.workbook.defined_name.DefinedName("ZONE", attr_text="D!$A$1:$A$6")
    f = [x.strip() for li in FORMULES.strip().splitlines() for x in li.split(" | ")]
    for i, t in enumerate(f, 1):
        ws.cell(i, 10, "=" + t)
    ws["L1"] = ArrayFormula("L1", "=SUM(IF(A1:A6>2,C1:C6,0))")
    ws["M1"] = ArrayFormula("M1:M6", "=A1:A6*C1:C6")
    ws["N1"] = ArrayFormula("N1", "=MAX((B1:B6=\"c\")*C1:C6)")
    ws["P1"] = SYNTHETIQUE
    wb.save(chemin)
    return f


def test_concordance_avec_tableur_independant(tmp_path):
    f = _classeur(tmp_path / "formules.xlsx")
    ct = cl.lire(recalculer(tmp_path / "formules.xlsx"))
    ref = cl.lire(tmp_path / "formules.xlsx")
    ev = ref.evaluateur()
    ecarts = []
    cibles = [("D", i, 10) for i in range(1, len(f) + 1)] + [("D", 1, 12), ("D", 1, 14)] + [("D", i, 13) for i in range(1, 7)]
    for k in cibles:
        attendu, obtenu = ct.valeurs_excel.get(k), ev.valeur(*k)
        if not comparer_valeurs(attendu, obtenu)[0]:
            ecarts.append((ref.cellules.get(k), attendu, str(obtenu)))
    assert len(cibles) > 180
    print(*ecarts, sep="\n")
    assert [e for e in ecarts if e[0] not in REGLES_PROPRES_A_EXCEL] == []
    for formule, _, obtenu in ecarts:
        assert obtenu == REGLES_PROPRES_A_EXCEL[formule]


# Cas où LibreOffice ne suit pas Excel : la valeur attendue est celle de la règle Excel.
REGLES_PROPRES_A_EXCEL = {
    '="a"&1.5&TRUE': "a1.5TRUE",
    '=SUM(A:A)*0+SUM(A1:A6,10,"3")': "34.5",  # un texte numérique donné directement à SOMME est converti
    "=XOR(TRUE,TRUE,TRUE)": "True",  # nom écrit sans préfixe par la bibliothèque de test
    "=SQRT(-1)": "#NUM!",
}


@pytest.mark.parametrize("formule,attendu", [
    ("-2^2", 4), ("2^3^2", 64), ("0^0", fx.NOMBRE), ("1=1.0000000000000001", True), ("0.1+0.2=0.3", True),
    ("ROUND(2.675,2)", 2.68), ('"10"+5', 15), ("TRUE>\"z\"", True), ("IFERROR(NA(),\"n\")", "n"), ("IFNA(1/0,1)", fx.DIV0),
    ("SWITCH(2,1,\"a\",2,\"b\",\"c\")", "b"), ("IFS(FALSE,1,TRUE,2)", 2), ("XLOOKUP(2,{1,2,3},{\"a\",\"b\",\"c\"})", "b"),
    ("XLOOKUP(9,{1,2,3},{1,2,3},\"rien\")", "rien"), ("MAXIFS({1,5,3},{1,0,1},1)", 3), ("TEXTJOIN(\"-\",TRUE,\"a\",\"\",\"b\")", "a-b"),
])
def test_regles_excel(formule, attendu):
    v = fx.Evaluateur({("F", 1, 1): "=" + formule}).valeur("F", 1, 1)
    assert v == attendu and type(v) in (type(attendu), float)


@pytest.mark.parametrize("formule", ["[1]Feuil1!A1", "Tableau1[Colonne]", "(A1,B2)", "A1:INDEX(B1:B9,3)", "1+", "A1 B2"])
def test_ecriture_non_geree_est_signalee(formule):
    with pytest.raises(FormuleNonPriseEnCharge):
        fx.analyser("=" + formule, "F")


def test_fonction_inconnue_bloque_au_lieu_d_approcher():
    with pytest.raises(FormuleNonPriseEnCharge):
        fx.Evaluateur({("F", 1, 1): "=MAFONCTION(1)"}).valeur("F", 1, 1)


def test_longue_chaine_et_circularite():
    c = {("F", 1, 1): 1.0} | {("F", i, 1): f"=A{i - 1}+1" for i in range(2, 6001)}
    assert fx.Evaluateur(c).valeur("F", 6000, 1) == 6000
    with pytest.raises(fx.ReferenceCirculaire):
        fx.Evaluateur({("F", 1, 1): "=B1", ("F", 1, 2): "=A1"}).valeur("F", 1, 1)
    # Une boucle dans une branche non utilisée n'en est pas une.
    assert fx.Evaluateur({("F", 1, 1): "=IF(TRUE,5,B1)", ("F", 1, 2): "=A1"}).valeur("F", 1, 1) == 5


def test_langue_du_poste():
    c = {("F", 1, 1): 1.5, ("F", 1, 2): '="L="&A1&(A1>1)'}
    assert fx.Evaluateur(c, langue="fr").valeur("F", 1, 2) == "L=1,5VRAI"
    assert fx.Evaluateur(c).valeur("F", 1, 2) == "L=1.5TRUE"
