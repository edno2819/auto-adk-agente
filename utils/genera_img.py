import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch
import os

exames = [
    {
        "code": "HEM001",
        "name": "Hemograma Completo",
        "category": "Hematologia",
        "material": "Sangue total com EDTA",
        "synonyms": ["hemograma", "contagem global", "CBC"],
        "preparo": "Jejum não obrigatório"
    },
    {
        "code": "HEM002",
        "name": "VHS - Velocidade de Hemossedimentação",
        "category": "Hematologia",
        "material": "Sangue total",
        "synonyms": ["VHS", "hemossedimentação", "ESR"],
        "preparo": "Jejum não obrigatório"
    }
]

output_dir = "exames_images"
os.makedirs(output_dir, exist_ok=True)

def gerar_imagem_exame(exame, output_dir):
    fig, ax = plt.subplots(figsize=(8, 5))
    fig.patch.set_facecolor("#f0f4f8")
    ax.set_facecolor("#f0f4f8")
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.axis("off")

    # Header background
    header = FancyBboxPatch((0.2, 7.8), 9.6, 1.9,
                            boxstyle="round,pad=0.1",
                            linewidth=0, facecolor="#1a73e8")
    ax.add_patch(header)

    # Código
    ax.text(0.6, 9.2, exame["code"],
            fontsize=14, fontweight="bold", color="white",
            va="center", ha="left")

    # Nome do exame
    ax.text(0.6, 8.5, exame["name"],
            fontsize=12, color="#e8f0fe",
            va="center", ha="left")

    # Card body
    body = FancyBboxPatch((0.2, 1.0), 9.6, 6.6,
                          boxstyle="round,pad=0.1",
                          linewidth=1, edgecolor="#d0d7de",
                          facecolor="white")
    ax.add_patch(body)

    # Campos
    campos = [
        ("🏷️  Categoria", exame["category"]),
        ("🧪  Material", exame["material"]),
        ("🍽️  Preparo", exame["preparo"]),
        ("🔁  Sinônimos", ", ".join(exame["synonyms"])),
    ]

    y = 7.0
    for label, valor in campos:
        ax.text(0.7, y, label,
                fontsize=9, fontweight="bold", color="#1a73e8", va="center")
        ax.text(0.7, y - 0.45, valor,
                fontsize=10, color="#333333", va="center")
        # Linha separadora
        ax.plot([0.5, 9.7], [y - 0.75, y - 0.75],
                color="#e0e0e0", linewidth=0.8)
        y -= 1.3

    # Rodapé
    footer = FancyBboxPatch((0.2, 0.2), 9.6, 0.7,
                            boxstyle="round,pad=0.05",
                            linewidth=0, facecolor="#e8f0fe")
    ax.add_patch(footer)
    ax.text(5, 0.55, "Clínica Médica São Lucas  |  Pedido de Exame",
            fontsize=8, color="#1a73e8", ha="center", va="center")

    filename = os.path.join(output_dir, f"{exame['code']}.png")
    plt.tight_layout()
    plt.savefig(filename, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"✅ Imagem gerada: {filename}")

for exame in exames:
    gerar_imagem_exame(exame, output_dir)

print("\nTodas as imagens foram geradas com sucesso!")