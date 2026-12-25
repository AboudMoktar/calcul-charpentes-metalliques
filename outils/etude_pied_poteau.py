"""Étude indépendante du défaut D1 : traction des tiges d'un pied comprimé et fléchi.

La platine est une poutre élasto-plastique posée sur un béton qui ne travaille qu'en compression, retenue par des tiges qui ne travaillent qu'en traction. Aucune hypothèse sur la position du centre de
compression : elle sort du calcul. Rien ne vient de `charpente` : ce programme ne partage aucune ligne avec la vérification qu'il contrôle.

    python outils/etude_pied_poteau.py
"""

from __future__ import annotations

import numpy as np

E, G = 210000.0, 81000.0


def calculer(N=200e3, M=60e6, hp=500.0, bp=400.0, tp=30.0, h=290.0, tf=14.0, entraxe=400.0, As=2 * 353.0, Lb=300.0, fck=25.0, fjd=11.11, fy=235.0, n=500, pas=60, plastique=True, profondeur=None) -> dict:
    """N (compression), M en N et N.mm. Rend la traction de la file, le centre de compression et la pression maximale.

    Béton : ressorts répartis, raideur Ec/h_eq avec h_eq la profondeur diffusée (par défaut la largeur de la platine), plafonnés à fjd. Tiges : E·As/Lb."""
    Ec = 22000 * ((fck + 8) / 10) ** 0.3
    dx = hp / n
    x = np.linspace(-hp / 2, hp / 2, n + 1)
    ks = Ec / (profondeur or bp) * bp * np.where((x == x[0]) | (x == x[-1]), dx / 2, dx)  # N/mm par nœud
    qmax = fjd * bp * np.where((x == x[0]) | (x == x[-1]), dx / 2, dx)
    kt = E * As / Lb
    it = [int(np.argmin(abs(x + entraxe / 2))), int(np.argmin(abs(x - entraxe / 2)))]
    iff = [int(np.argmin(abs(x + (h - tf) / 2))), int(np.argmin(abs(x - (h - tf) / 2)))]
    bras = x[iff[1]] - x[iff[0]]
    EI0, Mp = E * bp * tp**3 / 12, bp * tp**2 / 4 * fy
    EI = np.full(n, EI0)
    # le poteau est rigide devant la platine : ses deux semelles restent dans un même plan, qui descend de w0 et tourne de φ
    nd = 2 * (n + 1)
    contact, tendu, sig = np.ones(n + 1, bool), np.zeros(2, bool), None
    for tour in range(400):
        K, F = np.zeros((nd + 2, nd + 2)), np.zeros(nd + 2)  # w vers le bas, θ, puis les deux efforts de semelle (multiplicateurs)
        for i in range(n):
            k = EI[i] / dx**3 * np.array([[12, 6 * dx, -12, 6 * dx], [6 * dx, 4 * dx * dx, -6 * dx, 2 * dx * dx], [-12, -6 * dx, 12, -6 * dx], [6 * dx, 2 * dx * dx, -6 * dx, 4 * dx * dx]])
            d = np.arange(2 * i, 2 * i + 4)
            K[np.ix_(d, d)] += k
        cede = np.zeros(n + 1, bool) if sig is None else sig
        for i in range(n + 1):
            if contact[i]:
                if cede[i]:
                    F[2 * i] -= qmax[i]
                else:
                    K[2 * i, 2 * i] += ks[i]
        for q in (0, 1):
            if tendu[q]:
                K[2 * it[q], 2 * it[q]] += kt
        F[2 * iff[0]] += N / 2 - M / bras
        F[2 * iff[1]] += N / 2 + M / bras
        K, F = K[:nd, :nd], F[:nd]
        K[np.arange(nd), np.arange(nd)] += 1e-3
        u = np.linalg.solve(K, F)
        w = u[0::2]
        nc, nt = w > 0, np.array([w[i] < 0 for i in it])
        ns = nc & (w * ks >= qmax * (1 - 1e-9)) if plastique else np.zeros(n + 1, bool)
        # flexion de la platine : rigidité sécante au-delà du moment plastique
        th = u[1::2]
        courb = np.abs(np.diff(th)) / dx
        ne = np.where(courb * EI0 > Mp, Mp / np.maximum(courb, 1e-12), EI0) if plastique else EI
        stable = (nc == contact).all() and (nt == tendu).all() and (ns == cede).all() and np.allclose(ne, EI, rtol=2e-3)
        contact, tendu, sig, EI = nc, nt, ns, 0.5 * EI + 0.5 * ne
        if stable:
            break
    p = np.where(contact, np.where(cede, qmax, w * ks), 0.0)
    T = np.array([-w[i] * kt if tendu[q] else 0.0 for q, i in enumerate(it)])
    equilibre = abs(p.sum() - T.sum() - N) / N
    centre = float((p * x).sum() / p.sum())
    return {"T": float(T[0]), "centre": centre, "pression": float((p / (ks * (profondeur or bp) / Ec)).max()), "equilibre": float(equilibre), "tours": tour + 1, "moment": float((p * x).sum() - (T * x[it]).sum())}


def main() -> None:
    print("HEA 300, platine 500 × 400, 4 M24, N = 200 kN, M = 60 kN.m, béton C25")
    print(f"{'tp (mm)':>8} {'loi':>12} {'T file (kN)':>12} {'centre (mm)':>12} {'pression (MPa)':>15} {'équilibre':>10}")
    for tp in (10, 15, 20, 30, 40, 60, 100):
        for pl in (False, True):
            r = calculer(tp=float(tp), plastique=pl)
            if r["equilibre"] > 1e-3:
                print(f"{tp:8d} {'plastique' if pl else 'élastique':>12}   aucun équilibre : la platine se plastifie avant")
                continue
            print(f"{tp:8d} {'plastique' if pl else 'élastique':>12} {r['T'] / 1e3:12.1f} {r['centre']:12.0f} {r['pression']:15.1f} {r['equilibre']:10.1e}")
    print("\nSensibilité, tp = 30, loi plastique : longueur des tiges, profondeur du béton, maillage")
    for k in ({"Lb": 100.0}, {"Lb": 600.0}, {"profondeur": 200.0}, {"profondeur": 800.0}, {"n": 250}, {"n": 800}):
        print("  ", k, round(calculer(**k)["T"] / 1e3, 1))


if __name__ == "__main__":
    main()
