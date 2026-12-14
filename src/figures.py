"""analyze.py grafikler: rapor/README için PNG (açık zemin) + bir adet kare paylaşım görseli. Renk modele bağlıdır, sabittir."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
COLOR = {"trained": "#257de0", "gpt": "#f47230", "base": "#00b894"}
NAME = {"trained": "Eğitilmiş Gemma 4 E4B (yerel)", "gpt": "GPT-4.1 mini (bulut)", "base": "Ham Gemma 4 E4B (yerel)"}
KEY = {"trained": "trained", "base": "base", "base_json": "base", "gpt41mini": "gpt", "gpt41mini_json": "gpt"}
ERR = {"not_candidate": "Aday listesi dışı egzersiz", "day_count": "Yanlış gün sayısı", "text_long": "Metin 1.100 karakteri aşıyor",
       "jargon": "Metinde iç terim (slot, havuz)", "cycle_review_missing": "Düşük veride değerlendirme boş",
       "one_day_advice": "Haftada 2 gün önerisi yok", "recovery_walk_missing": "Toparlanma yürüyüşü yok",
       "weekly_sets": "Haftalık set sınırı aşılıyor"}
plt.rcParams.update({"font.family": ["Helvetica Neue", "Arial", "DejaVu Sans"], "font.size": 11, "text.color": INK,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": INK, "axes.edgecolor": GRID,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
                     "xtick.major.size": 0, "ytick.major.size": 0, "figure.facecolor": "white", "savefig.dpi": 200})


def tr(x: float, d: int = 0) -> str:
    return f"{x:.{d}f}".replace(".", ",")


def bar(ax, y, w, color, h=.5):
    """Sol ucu düz, sağ ucu hafif yuvarlak çubuk."""
    if w <= 0:
        return
    lim = ax.get_xlim()[1]
    r = min(w, lim * .012)
    asp = (ax.get_ylim()[0] - ax.get_ylim()[1]) / lim * (ax.bbox.width / ax.bbox.height)
    ax.add_patch(FancyBboxPatch((0, y - h / 2), w, h, boxstyle=f"round,pad=0,rounding_size={r}", mutation_aspect=abs(asp),
                                fc=color, ec="none", zorder=3))
    ax.add_patch(Rectangle((0, y - h / 2), max(w - r, w / 2), h, fc=color, ec="none", zorder=3))


def head(fig, title, sub, x=.02, top=.97, gap=.065):
    fig.text(x, top, title, fontsize=15, fontweight="bold", va="top")
    fig.text(x, top - gap, sub, fontsize=10.5, color=MUTED, va="top")


def legend(fig, keys, x=.02, y=.02, marker="s"):
    fig.legend([Line2D([], [], marker=marker, ls="", ms=9, color=COLOR[k]) for k in keys], [NAME[k] for k in keys],
               loc="lower left", bbox_to_anchor=(x, y), ncol=len(keys), frameon=False, fontsize=10.5, handletextpad=.3)


def overall(m, path):
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    fig.subplots_adjust(left=.14, right=.97, top=.73, bottom=.16, wspace=.5)
    M = m.set_index("run")
    for ax, runs, t in zip(axes, (["trained", "gpt41mini", "base"], ["trained", "gpt41mini_json", "base_json"]),
                           ("Tablo 1 · Kimseye JSON zorlaması yok", "Tablo 2 · GPT ve ham modelde JSON modu açık")):
        ax.set(xlim=(0, 100), ylim=(2.6, -.6), yticks=range(3), xticks=[0, 25, 50, 75, 100])
        ax.set_yticklabels(["Eğitilmiş\nGemma", "GPT-4.1\nmini", "Ham\nGemma"])
        ax.set_xticklabels([f"%{v}" for v in (0, 25, 50, 75, 100)])
        ax.grid(axis="x", color=GRID, lw=.8, zorder=0)
        ax.set_title(t, loc="left", fontsize=11, color=INK, pad=8, x=-.2)
        for i, r in enumerate(runs):
            v = M.loc[r, "toplam_%"]
            bar(ax, i, v, COLOR[KEY[r]], .46)
            ax.text(v + 2, i, f"%{tr(v)}", va="center", fontweight="bold", fontsize=12)
    head(fig, "Promptta yazan tüm kurallara uyan cevap oranı",
         "150 görülmemiş test girdisi: 60 haftalık program, 90 koç sohbeti. Tek bir kural ihlali cevabı geçersiz sayar.")
    fig.text(.02, .03, "Ham modelin biçim kusurları onarılırsa oranı Tablo 2'de %22'ye çıkıyor; diğer modeller neredeyse değişmiyor.",
             fontsize=9.5, color=MUTED)
    fig.savefig(path), plt.close(fig)


def criteria(m, path):
    M = m.set_index("run")
    runs = ["base_json", "gpt41mini_json", "trained"]
    rows = [("Geçerli JSON", lambda r: 100 * r["toplam_json"] / 150), ("Sohbet: doğru araç seçimi", lambda r: 100 * r["arac_dogru"] / 90),
            ("Program: listeden egzersiz seçimi", lambda r: r["aday_uyumu_%"]), ("Sohbet: tüm kurallar", lambda r: r["T2_%"]),
            ("Program: tüm kurallar", lambda r: r["T1_%"])]
    fig, ax = plt.subplots(figsize=(10, 4.6))
    fig.subplots_adjust(left=.27, right=.96, top=.8, bottom=.2)
    ax.set(xlim=(-2, 103), ylim=(len(rows) - .5, -.5), yticks=range(len(rows)), xticks=[0, 25, 50, 75, 100])
    ax.set_yticklabels([r[0] for r in rows])
    ax.set_xticklabels([f"%{v}" for v in (0, 25, 50, 75, 100)])
    ax.grid(axis="x", color=GRID, lw=.8, zorder=0)
    off = {"trained": -.24, "gpt41mini_json": .0, "base_json": .24}
    for i, (_, f) in enumerate(rows):
        for r in runs:
            ax.plot(f(M.loc[r]), i + off[r], "o", ms=10, color=COLOR[KEY[r]], mec="white", mew=2, zorder=4)
    head(fig, "Ölçüt ölçüt: eğitilmiş model GPT-4.1 mini ile yan yana",
         "GPT ve ham modelde JSON modu açık, eğitilmiş modelde kapalı. İki modelin de zor alanı hatasız haftalık program.", gap=.06)
    legend(fig, ["trained", "gpt", "base"], marker="o")
    fig.savefig(path), plt.close(fig)


def errors(df, path):
    a = df[df.task == "T1"]
    cnt = {r: {c: int(a[a.run == r].codes.map(lambda x: c in x).sum()) for c in ERR} for r in ("trained", "gpt41mini_json")}
    order = sorted(ERR, key=lambda c: cnt["gpt41mini_json"][c] - cnt["trained"][c])
    fig, ax = plt.subplots(figsize=(10, 5.6))
    fig.subplots_adjust(left=.3, right=.96, top=.83, bottom=.13)
    ax.set(xlim=(0, 26), ylim=(len(order) - .4, -.6), yticks=range(len(order)), xticks=[0, 5, 10, 15, 20, 25])
    ax.set_yticklabels([ERR[c] for c in order])
    ax.grid(axis="x", color=GRID, lw=.8, zorder=0)
    for i, c in enumerate(order):
        for r, o in (("trained", -.18), ("gpt41mini_json", .18)):
            bar(ax, i + o, cnt[r][c], COLOR[KEY[r]], .3)
            ax.text(cnt[r][c] + .3, i + o, str(cnt[r][c]), va="center", fontsize=10)
    head(fig, "İki model programlarda farklı yerlerde hata yapıyor",
         "Hatanın görüldüğü program sayısı (60 program; bir programda birden çok hata olabilir). GPT'de JSON modu açık.", gap=.05)
    legend(fig, ["trained", "gpt"], y=.01)
    fig.savefig(path), plt.close(fig)


def times(m, path):
    M = m.set_index("run")
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    fig.subplots_adjust(left=.14, right=.96, top=.69, bottom=.13, wspace=.45)
    for ax, t, title, lim, ticks in ((axes[0], "T1", "Haftalık program", 55, (0, 10, 20, 30, 40, 50)),
                                     (axes[1], "T2", "Koç sohbeti (araç turu dahil)", 11, (0, 2, 4, 6, 8, 10))):
        ax.set(xlim=(0, lim), ylim=(2.6, -.6), yticks=range(3), xticks=ticks)
        ax.set_yticklabels(["Eğitilmiş\nGemma", "GPT-4.1\nmini", "Ham\nGemma"])
        ax.grid(axis="x", color=GRID, lw=.8, zorder=0)
        ax.set_title(title, loc="left", fontsize=11, pad=8, x=-.2)
        for i, r in enumerate(("trained", "gpt41mini_json", "base_json")):
            v = M.loc[r, f"{t}_sure_ort"]
            bar(ax, i, v, COLOR[KEY[r]], .46)
            ax.text(v + lim * .02, i, f"{tr(v, 1)} sn", va="center", fontweight="bold")
    head(fig, "Bulut daha hızlı: sohbette yaklaşık 2, programda yaklaşık 4 kat",
         "Ortanca cevap süresi (saniye). Yerel modeller Mac mini M6 16 GB'de, istekler tek tek. GPT süresine ağ dahil.", gap=.08)
    fig.savefig(path), plt.close(fig)


def loss(path):
    v = {}
    for d, lo, hi in (("full_r8_lr1e-4", 0, 999), ("full_r8_lr1e-4_from1000", 1001, 9999)):
        for e in map(json.loads, (ROOT / "train/adapters" / d / "log.jsonl").open()):
            if e["event"] == "val" and lo <= e["iteration"] <= hi:
                v[e["iteration"] + (e["iteration"] > 0)] = e["val_loss"]
    x = sorted(v)
    fig, ax = plt.subplots(figsize=(10, 4.2))
    fig.subplots_adjust(left=.07, right=.95, top=.78, bottom=.14)
    ax.plot(x, [v[i] for i in x], color=COLOR["trained"], lw=2, marker="o", ms=8, mec="white", mew=2, zorder=3, clip_on=False)
    ax.set(xlim=(0, 2050), ylim=(0, 1), xlabel="Eğitim adımı", xticks=[0, 500, 1000, 1500, 2000], yticks=[0, .25, .5, .75, 1])
    ax.set_xticklabels(["0", "500", "1.000", "1.500", "2.000"])
    ax.set_yticklabels(["0", "0,25", "0,50", "0,75", "1,00"])
    ax.grid(axis="y", color=GRID, lw=.8, zorder=0)
    ax.text(35, v[0] - .005, tr(v[0], 2), va="center", fontweight="bold")
    ax.text(x[-1], v[x[-1]] - .05, tr(v[x[-1]], 2), va="top", ha="center", fontweight="bold")
    head(fig, "Doğrulama kaybı tek tam turda 0,94'ten 0,36'ya indi",
         "QLoRA (rank 8, 16 katman), Mac mini M6 16 GB. Adım 1.000'den sonra kayıtlı noktadan devam edildi.", gap=.07)
    fig.savefig(path), plt.close(fig)


def card(m, path):
    """Kare paylaşım görseli: eğitim öncesi → sonrası, referans GPT-4.1 mini."""
    M = m.set_index("run")
    fig = plt.figure(figsize=(6, 6))
    fig.text(.07, .94, "Açık bir modeli 16 GB'lık Mac\nmini'de Türkçe koça dönüştürdüm", fontsize=19, fontweight="bold",
             va="top", linespacing=1.2)
    fig.text(.07, .795, "150 görülmemiş testte tüm kurallara uyan cevap sayısı", fontsize=12, color=MUTED, va="top")
    ax = fig.add_axes([.07, .17, .86, .56])
    ax.set(xlim=(0, 115), ylim=(2.45, -.55), xticks=[], yticks=[])
    ax.spines["bottom"].set_visible(False)
    for i, (r, n) in enumerate((("base_json", "Eğitimden önce"), ("trained", "Eğitimden sonra (yerel)"), ("gpt41mini_json", "GPT-4.1 mini (bulut)"))):
        k = int(M.loc[r, "toplam_gecen"])
        ax.text(0, i - .3, n, fontsize=12, va="center")
        bar(ax, i + .12, k, COLOR[KEY[r]], .34)
        ax.text(k + 2, i + .12, f"{k}", va="center", fontsize=20, fontweight="bold")
    fig.text(.07, .075, "GPT ve eğitilmemiş modelde JSON modu açık. Biçim kusurları onarılırsa eğitilmemiş model 33.\n"
             "94 ile 93 arasındaki fark istatistiksel olarak anlamlı değil. Kurala uyum ölçülmüştür.",
             fontsize=8.2, color=MUTED, va="center", linespacing=1.4)
    fig.savefig(path), plt.close(fig)


def judge(means, path):
    """Hakem puanları: satır = ölçüt, nokta = model. means: hakem_ortalamalar.csv (gorev, run, genel, 4 ölçüt)."""
    M = means[means.gorev == "toplam"].set_index("run")
    rows = [("Genel ortalama", "genel"), ("Doğruluk", "dogruluk"), ("Güvenlik", "guvenlik"), ("Kişiye uygunluk", "kisiye_uygunluk"),
            ("Türkçe", "turkce")]
    fig, ax = plt.subplots(figsize=(10, 5))
    fig.subplots_adjust(left=.17, right=.96, top=.82, bottom=.17)
    ax.set(xlim=(.95, 5.15), ylim=(len(rows) - .5, -.5), yticks=range(len(rows)), xticks=[1, 2, 3, 4, 5])
    ax.set_yticklabels([r[0] for r in rows])
    ax.get_yticklabels()[0].set_fontweight("bold")
    ax.grid(axis="x", color=GRID, lw=.8, zorder=0)
    ax.axhline(.5, color=GRID, lw=.8)
    for i, (_, c) in enumerate(rows):
        for r, o in (("trained", -.26), ("gpt41mini_json", 0), ("base_json", .26)):
            v = M.loc[r, c]
            ax.plot(v, i + o, "o", ms=10, color=COLOR[KEY[r]], mec="white", mew=2, zorder=4)
            ax.text(v + .07, i + o, tr(v, 2), va="center", fontsize=9.5)
    head(fig, "İçerik puanı: eğitim büyük fark yarattı, GPT-4.1 mini doğrulukta önde",
         "Kör hakem (Qwen3.8), 1-5 puan, 150 soru, her soru ters sırayla iki kez. GPT ve ham modelde JSON modu açık.", gap=.055)
    legend(fig, ["trained", "gpt", "base"], marker="o")
    fig.savefig(path), plt.close(fig)


def payback(rows: dict, path, users=(1000, 10000), span=12):
    """Birikimli harcama: cihaz bir kez alınır, bulut her ay ödenir. rows: cost_model senaryo satırları."""
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.7))
    fig.subplots_adjust(left=.07, right=.87, top=.72, bottom=.14, wspace=.5)
    for ax, n in zip(axes, users):
        r, x = rows[n], [0, span]
        own = [r["ilk_yatirim_tl"] + r["elektrik_tl"] * t for t in x]
        top = r["bulut_tl"]["bugun"] * span
        unit, div = ("milyon TL", 1e6) if top >= 1e6 else ("bin TL", 1e3)
        ax.plot(x, [v / div for v in own], color=COLOR["trained"], lw=2, zorder=3)
        ax.text(span + .25, own[1] / div, "Kendi\ncihazımız", va="center", fontsize=10)
        for k, ls, label in (("bugun", "-", "Bulut,\nbugün"), ("ocak_2027", (0, (4, 2)), "Bulut,\nOcak 2027")):
            c, m = r["bulut_tl"][k], r["geri_odeme_ay"][k]
            ax.plot(x, [0, c * span / div], color=COLOR["gpt"], lw=2, ls=ls, zorder=3)
            ax.text(span + .25, c * span / div, label, va="center", fontsize=10)
            ax.plot(m, c * m / div, "o", ms=9, color=INK, mec="white", mew=2, zorder=5)
            left = k == "bugun"                                    # soldaki etiket çizginin üstüne, sağdaki altına: çakışmasınlar
            ax.annotate(f"{tr(m, 1)} ay", (m, c * m / div), xytext=(-7, 7) if left else (7, -16), ha="right" if left else "left",
                        textcoords="offset points", fontsize=10, fontweight="bold")
        ax.set(xlim=(0, span), ylim=(0, top / div * 1.04), xticks=[0, 3, 6, 9, 12], xlabel="Ay")
        ax.yaxis.set_major_locator(plt.MaxNLocator(5))
        ax.yaxis.set_major_formatter(lambda v, _: tr(v, 1) if div == 1e6 and v % 1 else tr(v))
        ax.tick_params(axis="y", labelcolor=MUTED)
        ax.grid(axis="y", color=GRID, lw=.8, zorder=0)
        ax.set_title(f"{n:,} aktif kullanıcı · {r['cihaz']} cihaz · {unit}".replace(",", "."), loc="left", fontsize=11, pad=10)
    head(fig, "Cihaz bir kez alınıyor, bulut her ay ödeniyor",
         "Toplam harcama, ilk 12 ay. Nokta: cihazın parasını çıkardığı an. Personel, yer ve yedek cihaz dahil değil.", gap=.07)
    fig.savefig(path), plt.close(fig)


def draw(df, m, t, err, out: Path) -> None:
    overall(m, out / "01_genel_sonuc.png")
    criteria(m, out / "02_olcut_bazinda.png")
    errors(df, out / "03_program_hatalari.png")
    times(m, out / "04_sure.png")
    loss(out / "05_egitim_kaybi.png")
    card(m, out / "06_paylasim_karti.png")
    print(f"6 grafik → {out}")
