from django.contrib import admin
from django.utils.html import format_html
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import Categoria, Armazem, Equipamento, Movimento
from .forms import MovimentoForm


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nome", "descricao")
    search_fields = ("nome",)
    ordering = ("nome",)


@admin.register(Armazem)
class ArmazemAdmin(admin.ModelAdmin):
    list_display = ("nome",)
    search_fields = ("nome",)
    ordering = ("nome",)


@admin.register(Equipamento)
class EquipamentoAdmin(admin.ModelAdmin):
    list_select_related = ("categoria", "resp_armazem", "resp_utilizador")

    list_display = (
        "nome",
        "numero_serie",
        "categoria",
        "estado_equipamento_colorido",
        "responsavel",
        "data_aquisicao",
    )
    search_fields = ("nome", "numero_serie", "descricao")
    list_filter = ("categoria", "estado_equipamento", "data_aquisicao")
    autocomplete_fields = (
        "categoria",
        "resp_armazem",
        "resp_utilizador",
    )
    readonly_fields = ("data_criacao",)
    ordering = ("nome",)

    fieldsets = (
        (None, {"fields": ("nome", "numero_serie", "categoria", "descricao")}),
        (
            "Estado e Responsável",
            {
                "fields": ("estado_equipamento", "resp_armazem", "resp_utilizador"),
                "description": "Nota: Se não selecionar responsável, será atribuído automaticamente ao armazém",
            },
        ),
        ("Datas", {"fields": ("data_aquisicao", "data_criacao")}),
    )

    def estado_equipamento_colorido(self, obj):
        colors = {
            Equipamento.EstadoEquipamento.DISPONIVEL: "green",
            Equipamento.EstadoEquipamento.EM_USO: "blue",
            Equipamento.EstadoEquipamento.MANUTENCAO: "orange",
            Equipamento.EstadoEquipamento.OBSOLETO: "red",
        }
        color = colors.get(obj.estado_equipamento, "black")
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}</span>',
            color,
            obj.get_estado_equipamento_display(),
        )

    estado_equipamento_colorido.short_description = "Estado"

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.resp_utilizador:
            return self.readonly_fields + ("estado_equipamento",)
        return self.readonly_fields


@admin.register(Movimento)
class MovimentoAdmin(admin.ModelAdmin):
    form = MovimentoForm

    list_select_related = (
        "equipamento",
        "origem_armazem",
        "origem_utilizador",
        "destino_armazem",
        "destino_utilizador",
    )

    list_display = (
        "equipamento",
        "origem",
        "destino",
        "estado_movimento_colorido",
        "data_criacao",
        "data_aprovacao",
    )
    list_filter = ("estado_movimento", "data_criacao", "data_aprovacao")

    readonly_fields = (
        "estado_movimento",
        "origem_armazem",
        "origem_utilizador",
        "data_criacao",
        "data_aprovacao",
    )

    search_fields = (
        "equipamento__nome",
        "equipamento__numero_serie",
        "origem_utilizador__username",
        "destino_utilizador__username",
        "origem_armazem__nome",
        "destino_armazem__nome",
    )
    date_hierarchy = "data_criacao"
    ordering = ("-data_criacao",)

    actions = ["aprovar_movimentos", "rejeitar_movimentos"]

    fieldsets = (
        (None, {"fields": ("equipamento", "estado_movimento")}),
        (
            "Destino",
            {"fields": ("destino_armazem", "destino_utilizador", "data_movimento")},
        ),
        (
            "Informação Automática (Origem)",
            {
                "fields": (
                    "origem_armazem",
                    "origem_utilizador",
                ),
            },
        ),
        (
            "Datas",
            {
                "fields": (
                    "data_criacao",
                    "data_aprovacao",
                )
            },
        ),
    )

    def origem(self, obj):
        return obj.origem

    def destino(self, obj):
        return obj.destino

    def estado_movimento_colorido(self, obj):
        colors = {
            Movimento.EstadoMovimento.PENDENTE: "orange",
            Movimento.EstadoMovimento.APROVADO: "green",
            Movimento.EstadoMovimento.REJEITADO: "red",
        }
        color = colors.get(obj.estado_movimento, "black")
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}</span>',
            color,
            obj.get_estado_movimento_display(),
        )

    estado_movimento_colorido.short_description = "Estado"

    @admin.action(description="Aprovar movimentos selecionados")
    def aprovar_movimentos(self, request, queryset):
        aprovados = 0
        erros = 0

        for movimento in queryset:
            try:
                with transaction.atomic():
                    movimento.aprovar(aprovador=request.user)
                    aprovados += 1
            except ValidationError as e:
                erros += 1
                self.message_user(
                    request,
                    f"Erro no movimento {movimento.id}: {e}",
                    level=messages.ERROR,
                )

        if aprovados:
            self.message_user(
                request,
                f"{aprovados} movimentos aprovados com sucesso.",
                level=messages.SUCCESS,
            )

    @admin.action(description="Rejeitar movimentos selecionados")
    def rejeitar_movimentos(self, request, queryset):
        atualizados = queryset.update(
            estado_movimento=Movimento.EstadoMovimento.REJEITADO
        )
        self.message_user(
            request, f"{atualizados} movimentos rejeitados.", level=messages.INFO
        )

    def save_model(self, request, obj, form, change):
        try:
            obj.full_clean()
            super().save_model(request, obj, form, change)
        except ValidationError as e:
            self.message_user(request, f"Erro de validação: {e}", level=messages.ERROR)
