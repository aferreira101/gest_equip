from django.urls import path
from . import views

app_name = "gestao"

urlpatterns = [
    # === AUTENTICAÇÃO ===
    path("login/", views.custom_login, name="login"),
    path("logout/", views.custom_logout, name="logout"),
    # === DASHBOARD ===
    path("", views.home, name="home"),
    # === EQUIPAMENTOS ===
    # Lista global (apenas Staff)
    path("equipamentos/", views.lista_equipamentos, name="lista_equipamentos"),
    # Lista pessoal (Qualquer utilizador)
    path("meus-equipamentos/", views.meus_equipamentos, name="meus_equipamentos"),
    # Detalhes e Edição
    path(
        "equipamentos/<int:pk>/", views.detalhe_equipamento, name="detalhe_equipamento"
    ),
    path(
        "equipamentos/novo/",
        views.EquipamentoCreateView.as_view(),
        name="novo_equipamento",
    ),
    path(
        "equipamentos/<int:pk>/editar/",
        views.EquipamentoUpdateView.as_view(),
        name="editar_equipamento",
    ),
    # Histórico
    path(
        "equipamentos/<int:equipamento_id>/movimentos/",
        views.movimentos_equipamento,
        name="movimentos_equipamento",
    ),
    # Devolver
    path(
        "equipamentos/<int:equipamento_id>/devolver/",
        views.devolver_equipamento,
        name="devolver_equipamento",
    ),
    # === MOVIMENTOS (WORKFLOW) ===
    path("movimentos/", views.lista_movimentos, name="lista_movimentos"),
    path(
        "movimentos/pendentes/",
        views.lista_movimentos_pendentes,
        name="lista_pendentes",
    ),
    # Criar movimento (Equipamento específico vs Qualquer)
    path(
        "equipamentos/<int:equipamento_id>/movimentos/novo/",
        views.novo_movimento,
        name="novo_movimento",
    ),
    path("movimentos/novo/", views.novo_movimento, name="novo_movimento_geral"),
    # Aprovar/Rejeitar movimento
    path(
        "movimentos/<int:pk>/decidir/",
        views.decidir_movimento,
        name="decidir_movimento",
    ),
    # Scanner QR Code
    path("equipamentos/<int:pk>/scan/", views.router_qr_scan, name="qr_scan"),
    # === GESTÃO (STAFF) ===
    path("armazem/", views.gestao_armazem, name="gestao_armazem"),
    path(
        "armazem/devolucoes/",
        views.lista_devolucoes_armazem,
        name="lista_devolucoes_armazem",
    ),
]
