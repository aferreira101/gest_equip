from django.contrib.auth import login, logout, get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.forms import ValidationError
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse_lazy
from django.views.generic import CreateView, UpdateView
from django.db import transaction
from django.db.models import Count, Case, When, IntegerField, Prefetch
from .models import Equipamento, Movimento, Armazem, Categoria
from .forms import EquipamentoForm, MovimentoForm
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger

User = get_user_model()


# Autenticação
def custom_login(request):
    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            return redirect("gestao:home")
    else:
        form = AuthenticationForm()

    return render(request, "gestao/authentication/login.html", {"form": form})


def custom_logout(request):
    logout(request)
    return render(request, "gestao/authentication/logout.html")


# Home
@login_required
def home(request):
    movimentos_prefetch = Prefetch(
        "movimento_set",
        queryset=Movimento.objects.select_related(
            "origem_armazem",
            "destino_armazem",
            "origem_utilizador",
            "destino_utilizador",
        ).order_by("-data_criacao"),
    )

    # Equipamentos atualmente em posse do utilizador
    equipamentos_em_posse = (
        Equipamento.objects.filter(resp_utilizador=request.user)
        .select_related("categoria")
        .prefetch_related(movimentos_prefetch)
    )

    # Movimentos pendentes para o utilizador (movimentos pendentes que outras pessoas iniciaram, mas o destino é o utilizador)
    pedidos_para_utilizador = Movimento.objects.filter(
        destino_utilizador=request.user,
        estado_movimento=Movimento.EstadoMovimento.PENDENTE,
    ).select_related("equipamento", "origem_utilizador", "origem_armazem")

    context = {
        "equipamentos_em_posse": equipamentos_em_posse,
        "pedidos_para_utilizador": pedidos_para_utilizador,
    }

    return render(request, "gestao/home.html", context)


# Equipamentos
@login_required
def lista_equipamentos(request):
    if not request.user.is_staff:
        return redirect("gestao:home")

    equipamentos = (
        Equipamento.objects.all().com_responsaveis().com_historico_movimentos()
    )

    # GETs dos filtros
    search = request.GET.get("search", "")
    responsavel = request.GET.get("responsavel")
    estado = request.GET.get("estado")
    categoria = request.GET.get("categoria")
    inicio = request.GET.get("data_aquisicao_inicio")
    fim = request.GET.get("data_aquisicao_fim")

    # Filtros
    equipamentos = equipamentos.search(search).filtrar_por_responsavel_str(responsavel)

    # Estado
    if estado:
        equipamentos = equipamentos.filter(estado_equipamento=estado)

    # Categoria
    if categoria:
        equipamentos = equipamentos.filter(categoria_id=categoria)

    # Data
    if inicio:
        equipamentos = equipamentos.filter(data_aquisicao__date__gte=inicio)
    if fim:
        equipamentos = equipamentos.filter(data_aquisicao__date__lte=fim)

    # Ordenação
    ordenar_por = request.GET.get("ordenar", "data")
    direcao = request.GET.get("direcao", "desc")

    mapa_ordenacao = {
        "nome": "nome",
        "serie": "numero_serie",
        "categoria": "categoria__nome",
        "data": "data_aquisicao",
        "estado": "estado_equipamento",
        "responsavel": "resp_utilizador__username",  # Ordena pelo nome do user
    }

    campo_bd = mapa_ordenacao.get(ordenar_por, "data_aquisicao")
    if direcao == "desc":
        campo_bd = f"-{campo_bd}"

    equipamentos = equipamentos.order_by(campo_bd)

    # Estatísticas (calcular numa única query)
    stats = equipamentos.aggregate(
        total=Count("id"),
        disponiveis=Count(
            Case(
                When(
                    estado_equipamento=Equipamento.EstadoEquipamento.DISPONIVEL,
                    then=1,
                ),
                output_field=IntegerField(),
            )
        ),
        em_uso=Count(
            Case(
                When(
                    estado_equipamento=Equipamento.EstadoEquipamento.EM_USO,
                    then=1,
                ),
                output_field=IntegerField(),
            )
        ),
        manutencao=Count(
            Case(
                When(
                    estado_equipamento=Equipamento.EstadoEquipamento.MANUTENCAO,
                    then=1,
                ),
                output_field=IntegerField(),
            )
        ),
        obsoletos=Count(
            Case(
                When(
                    estado_equipamento=Equipamento.EstadoEquipamento.OBSOLETO,
                    then=1,
                ),
                output_field=IntegerField(),
            )
        ),
    )

    # Paginação
    paginator = Paginator(equipamentos, 10)
    page = request.GET.get("page")

    try:
        equipamentos_paginados = paginator.page(page)
    except PageNotAnInteger:
        equipamentos_paginados = paginator.page(1)
    except EmptyPage:
        equipamentos_paginados = paginator.page(paginator.num_pages)

    # Dados auxiliares para os filtros
    categorias = Categoria.objects.all()
    armazens = Armazem.objects.all()
    utilizadores_com_equipamentos = User.objects.filter(
        id__in=Equipamento.objects.filter(resp_utilizador__isnull=False)
        .values_list("resp_utilizador", flat=True)
        .distinct()
    )

    context = {
        "equipamentos": equipamentos_paginados,
        "estados": Equipamento.EstadoEquipamento.choices,
        "categorias": categorias,
        "armazens": armazens,
        "utilizadores_com_equipamentos": utilizadores_com_equipamentos,
        # Stats
        "total_equipamentos": stats.get("total") or 0,
        "disponiveis": stats.get("disponiveis") or 0,
        "em_uso": stats.get("em_uso") or 0,
        "manutencao": stats.get("manutencao") or 0,
        "obsoletos": stats.get("obsoletos") or 0,
        # Filtros e Ordenação
        "filtros_aplicados": {
            "estado": estado,
            "categoria": categoria,
            "responsavel": responsavel,
            "data_aquisicao_inicio": inicio,
            "data_aquisicao_fim": fim,
            "search": search,
        },
        "ordenar_por": ordenar_por,
        "direcao": direcao,
    }
    return render(request, "gestao/equipamentos/lista_equipamentos.html", context)


@login_required
def detalhe_equipamento(request, pk):
    # Pré-carrega relações do equipamento para evitar queries no template
    equipamento = get_object_or_404(
        Equipamento.objects.select_related(
            "categoria", "resp_armazem", "resp_utilizador"
        ),
        pk=pk,
    )

    # Pré-carrega relações usadas nos movimentos
    movimentos = (
        Movimento.objects.filter(equipamento=equipamento)
        .select_related(
            "origem_armazem",
            "destino_armazem",
            "origem_utilizador",
            "destino_utilizador",
        )
        .order_by("-data_criacao")
    )

    movimento_pendente = movimentos.filter(
        estado_movimento=Movimento.EstadoMovimento.PENDENTE
    ).first()
    pode_devolver = (
        equipamento.resp_utilizador == request.user
        and equipamento.pode_ser_movimentado
        and not movimento_pendente
    )

    context = {
        "equipamento": equipamento,
        "movimentos": movimentos,
        "pode_devolver": pode_devolver,
        "movimento_pendente": movimento_pendente,
    }
    return render(request, "gestao/equipamentos/detalhe_equipamento.html", context)


class EquipamentoCreateView(LoginRequiredMixin, UserPassesTestMixin, CreateView):
    model = Equipamento
    form_class = EquipamentoForm
    template_name = "gestao/equipamentos/novo_equipamento.html"

    success_url = reverse_lazy("gestao:lista_equipamentos")

    def test_func(self):
        return self.request.user.is_staff


class EquipamentoUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView):
    model = Equipamento
    form_class = EquipamentoForm
    template_name = "gestao/equipamentos/editar_equipamento.html"

    def test_func(self):
        return self.request.user.is_staff

    def get_form(self, form_class=None):
        form = super().get_form(form_class)

        # Desativa campos de responsáveis na edição
        form.fields["resp_armazem"].disabled = True
        form.fields["resp_utilizador"].disabled = True
        return form

    def get_success_url(self):
        return reverse_lazy("gestao:detalhe_equipamento", kwargs={"pk": self.object.pk})


@login_required
def meus_equipamentos(request):
    # Filtra equipamentos do utilizador atual
    equipamentos = Equipamento.objects.filter(
        resp_utilizador=request.user
    ).select_related("categoria")

    # Pesquisa
    search = request.GET.get("search", "")
    if search:
        equipamentos = equipamentos.search(search)

    # Ordenação
    ordenar_por = request.GET.get("ordenar", "data")
    direcao = request.GET.get("direcao", "desc")

    mapa_ordenacao = {
        "nome": "nome",
        "data": "data_aquisicao",
        "estado": "estado_equipamento",
        "serie": "numero_serie",
        "categoria": "categoria__nome",
    }
    campo_bd = mapa_ordenacao.get(ordenar_por, "data_aquisicao")
    if direcao == "desc":
        campo_bd = f"-{campo_bd}"

    equipamentos = equipamentos.order_by(campo_bd)

    paginator = Paginator(equipamentos, 5)  # 5 por página
    page = request.GET.get("page")
    try:
        equipamentos_paginados = paginator.page(page)
    except PageNotAnInteger:
        equipamentos_paginados = paginator.page(1)
    except EmptyPage:
        equipamentos_paginados = paginator.page(paginator.num_pages)

    context = {
        "equipamentos": equipamentos_paginados,
        "search": search,
        "ordenar_por": ordenar_por,
        "direcao": direcao,
    }
    return render(request, "gestao/equipamentos/meus_equipamentos.html", context)


# Movimentos
@login_required
def lista_movimentos(request):
    if not request.user.is_staff:
        return redirect("gestao:home")

    movimentos = (
        Movimento.objects.all()
        .select_related(
            "equipamento",
            "origem_armazem",
            "origem_utilizador",
            "destino_armazem",
            "destino_utilizador",
        )
        .order_by("-data_criacao")
    )

    # Filtrar por estado
    estado = request.GET.get("estado")
    if estado:
        movimentos = movimentos.filter(estado_movimento=estado)

    # Filtrar por origem
    origem = request.GET.get("origem")
    if origem:
        if origem.startswith("armazem_"):
            armazem_id = origem.replace("armazem_", "")
            movimentos = movimentos.filter(origem_armazem_id=armazem_id)
        elif origem.startswith("user_"):
            user_id = origem.replace("user_", "")
            movimentos = movimentos.filter(origem_utilizador_id=user_id)

    # Filtrar por destino
    destino = request.GET.get("destino")
    if destino:
        if destino.startswith("armazem_"):
            armazem_id = destino.replace("armazem_", "")
            movimentos = movimentos.filter(destino_armazem_id=armazem_id)
        elif destino.startswith("user_"):
            user_id = destino.replace("user_", "")
            movimentos = movimentos.filter(destino_utilizador_id=user_id)

    # Filtrar por data
    data_inicio = request.GET.get("data_inicio")
    data_fim = request.GET.get("data_fim")

    if data_inicio:
        movimentos = movimentos.filter(data_criacao__date__gte=data_inicio)
    if data_fim:
        movimentos = movimentos.filter(data_criacao__date__lte=data_fim)

    # Ordenação
    ordenar_por = request.GET.get("ordenar", "data")
    direcao = request.GET.get("direcao", "desc")

    mapa_ordenacao = {
        "data": "data_criacao",
        "equipamento": "equipamento__nome",
        "estado": "estado_movimento",
    }

    campo_bd = mapa_ordenacao.get(ordenar_por, "data_criacao")
    if direcao == "desc":
        campo_bd = f"-{campo_bd}"

    movimentos = movimentos.order_by(campo_bd)

    # Obter lista de armazéns e utilizadores para os filtros
    armazens = Armazem.objects.all()

    # Obter todos os IDs de utilizdores que aparecem em movimentos
    user_ids_origem = (
        Movimento.objects.filter(origem_utilizador__isnull=False)
        .values_list("origem_utilizador", flat=True)
        .distinct()
    )
    user_ids_destino = (
        Movimento.objects.filter(destino_utilizador__isnull=False)
        .values_list("destino_utilizador", flat=True)
        .distinct()
    )

    # Combinar e obter utilizadores únicos
    all_user_ids = set(user_ids_origem) | set(user_ids_destino)
    users = User.objects.filter(id__in=all_user_ids)

    # Estatísticas (calcular em uma única query)
    mov_stats = movimentos.aggregate(
        total=Count("id"),
        pendentes=Count(
            Case(
                When(estado_movimento=Movimento.EstadoMovimento.PENDENTE, then=1),
                output_field=IntegerField(),
            )
        ),
        aprovados=Count(
            Case(
                When(estado_movimento=Movimento.EstadoMovimento.APROVADO, then=1),
                output_field=IntegerField(),
            )
        ),
        rejeitados=Count(
            Case(
                When(estado_movimento=Movimento.EstadoMovimento.REJEITADO, then=1),
                output_field=IntegerField(),
            )
        ),
    )

    # Paginação
    paginator = Paginator(movimentos, 10)
    page = request.GET.get("page")

    try:
        movimentos_paginados = paginator.page(page)
    except PageNotAnInteger:
        movimentos_paginados = paginator.page(1)
    except EmptyPage:
        movimentos_paginados = paginator.page(paginator.num_pages)

    context = {
        "movimentos": movimentos_paginados,
        "estados": Movimento.EstadoMovimento.choices,
        "armazens": armazens,
        "users": users,
        # Stats
        "total_movimentos": mov_stats.get("total") or 0,
        "pendentes": mov_stats.get("pendentes") or 0,
        "aprovados": mov_stats.get("aprovados") or 0,
        "rejeitados": mov_stats.get("rejeitados") or 0,
        # Ordenação
        "ordenar_por": ordenar_por,
        "direcao": direcao,
    }
    return render(request, "gestao/movimentos/lista_movimentos.html", context)


@login_required
def novo_movimento(request, equipamento_id=None):
    equipamento = None
    template = "gestao/movimentos/novo_movimento_geral.html"

    if equipamento_id:
        equipamento = get_object_or_404(Equipamento, id=equipamento_id)
        template = "gestao/movimentos/novo_movimento.html"

        if not equipamento.pode_ser_movimentado:
            messages.error(request, "Este equipamento não pode ser movimentado.")

            return redirect("gestao:detalhe_equipamento", equipamento.id)

        # Verificar existência de movimentos pendentes
        if Movimento.objects.verificar_pendentes(equipamento):
            messages.error(
                request,
                "Já existe um movimento pendente para este equipamento. Aguarde a sua resolução.",
            )
            return redirect("gestao:movimentos_equipamento", equipamento.id)

    if request.method == "POST":
        form = MovimentoForm(request.POST, equipamento_predefinido=equipamento)

        if form.is_valid():
            try:
                movimento, mensagem = Movimento.objects.criar_com_regras_negocio(
                    form=form, user=request.user
                )

                messages.success(request, mensagem)

                # Redireciona para o detalhe do equipamento ou lista
                if equipamento:
                    return redirect("gestao:detalhe_equipamento", pk=equipamento.id)
                return redirect("gestao:lista_movimentos")

            except ValidationError as e:
                msg = e.message if hasattr(e, "message") else str(e)
                messages.error(request, msg)
            except Exception as e:
                # Erros inesperados de sistema
                messages.error(
                    request, "Ocorreu um erro inesperado. Contacte o suporte."
                )

    else:
        # Pré-preenche o equipamento se vier com ID
        form = MovimentoForm(equipamento_predefinido=equipamento)

    return render(request, template, {"form": form, "equipamento": equipamento})


@login_required
def movimentos_equipamento(request, equipamento_id):
    equipamento = get_object_or_404(
        Equipamento.objects.select_related(
            "categoria", "resp_armazem", "resp_utilizador"
        ),
        id=equipamento_id,
    )

    movimentos = (
        Movimento.objects.filter(equipamento=equipamento)
        .select_related(
            "origem_armazem",
            "destino_armazem",
            "origem_utilizador",
            "destino_utilizador",
        )
        .order_by("-data_movimento")
    )

    paginator = Paginator(movimentos, 5)  # 5 movimentos por página
    page = request.GET.get("page")
    try:
        movimentos_paginados = paginator.page(page)
    except PageNotAnInteger:
        movimentos_paginados = paginator.page(1)
    except EmptyPage:
        movimentos_paginados = paginator.page(paginator.num_pages)

    return render(
        request,
        "gestao/movimentos/movimentos_equipamento.html",
        {
            "equipamento": equipamento,
            "movimentos": movimentos_paginados,
        },
    )


def staff_required(view_func):
    # Decorator para views que requerem staff
    def wrapper(request, *args, **kwargs):
        if not request.user.is_staff:
            messages.error(request, "Acesso restrito a administradores.")
            return redirect("gestao:home")
        return view_func(request, *args, **kwargs)

    return wrapper


@login_required
def lista_movimentos_pendentes(request):
    movimentos = (
        Movimento.objects.filter(
            destino_utilizador=request.user,
            estado_movimento=Movimento.EstadoMovimento.PENDENTE,
        )
        .select_related("equipamento", "origem_utilizador", "origem_armazem")
        .order_by("-data_criacao")
    )

    # Ordenação
    ordenar_por = request.GET.get("ordenar", "data")
    direcao = request.GET.get("direcao", "desc")

    mapa_ordenacao = {
        "equipamento": "equipamento__nome",
        "data": "data_criacao",
        "estado": "estado_movimento",
    }

    campo_bd = mapa_ordenacao.get(ordenar_por, "data_criacao")

    if direcao == "desc":
        campo_bd = f"-{campo_bd}"

    movimentos = movimentos.order_by(campo_bd)

    paginator = Paginator(movimentos, 5)  # 5 por página
    page = request.GET.get("page")
    try:
        movimentos_paginados = paginator.page(page)
    except PageNotAnInteger:
        movimentos_paginados = paginator.page(1)
    except EmptyPage:
        movimentos_paginados = paginator.page(paginator.num_pages)

    context = {
        "movimentos": movimentos_paginados,
        "ordenar_por": ordenar_por,
        "direcao": direcao,
    }

    return render(
        request,
        "gestao/movimentos/lista_pendentes.html",
        context,
    )


# Armazem
@login_required
@staff_required
def gestao_armazem(request):
    # Apenas staff pode aceder
    # Equipamentos atualmente no armazém
    movimentos_prefetch = Prefetch(
        "movimento_set",
        queryset=Movimento.objects.select_related(
            "origem_armazem",
            "destino_armazem",
            "origem_utilizador",
            "destino_utilizador",
        ).order_by("-data_criacao"),
    )

    # Equipamentos atualmente em stock (no armazém)
    equipamentos_em_stock = Equipamento.objects.filter(
        resp_armazem__isnull=False
    ).select_related("resp_armazem", "categoria")

    # Paginação para equipamentos em stock (5 por página)
    paginator = Paginator(equipamentos_em_stock, 5)
    page = request.GET.get("page")
    try:
        equipamentos_pagina = paginator.page(page)
    except PageNotAnInteger:
        equipamentos_pagina = paginator.page(1)
    except EmptyPage:
        equipamentos_pagina = paginator.page(paginator.num_pages)

    # Movimentos de devolução pendentes (utilizador → armazém)
    devolucoes_pendentes = Movimento.objects.filter(
        estado_movimento=Movimento.EstadoMovimento.PENDENTE,
        destino_armazem__isnull=False,
        origem_utilizador__isnull=False,
    ).select_related("equipamento", "origem_utilizador")

    context = {
        "equipamentos_em_stock": equipamentos_pagina,
        "devolucoes_pendentes": devolucoes_pendentes,
    }
    return render(request, "gestao/gestao_armazem.html", context)


# Decorator para verificar se o user pode decidir movimento
def pode_decidir_movimento(view_func):
    def wrapper(request, pk, *args, **kwargs):
        movimento = get_object_or_404(Movimento, pk=pk)

        if movimento.estado_movimento != Movimento.EstadoMovimento.PENDENTE:
            messages.error(request, "Este movimento já foi resolvido.")
            return redirect("gestao:home")

        pode_decidir = False
        if movimento.destino_utilizador == request.user:
            pode_decidir = True
        elif movimento.destino_armazem and request.user.is_staff:
            pode_decidir = True

        if not pode_decidir:
            messages.error(request, "Não tem permissão para decidir este movimento.")
            if request.user.is_staff:
                return redirect("gestao:lista_movimentos")
            return redirect("gestao:home")

        return view_func(request, pk, *args, **kwargs)

    return wrapper


@login_required
@pode_decidir_movimento
def decidir_movimento(request, pk):
    movimento = get_object_or_404(Movimento, pk=pk)

    if request.method == "POST":
        try:
            with transaction.atomic():
                acao = request.POST.get("acao")

                if acao == "aprovar":
                    movimento.aprovar(aprovador=request.user)
                    messages.success(request, "Movimento aprovado com sucesso!")

                elif acao == "rejeitar":
                    movimento.rejeitar()
                    messages.warning(request, "Movimento rejeitado.")

                else:
                    messages.error(request, "Ação inválida.")
                    return redirect("gestao:decidir_movimento", pk=pk)

        except ValidationError as e:
            messages.error(request, str(e))
            return redirect("gestao:decidir_movimento", pk=pk)

        if request.user.is_staff:
            return redirect("gestao:gestao_armazem")
        else:
            return redirect("gestao:home")

    context = {"movimento": movimento}
    return render(request, "gestao/movimentos/decidir_movimento.html", context)


@login_required
def devolver_equipamento(request, equipamento_id):
    equipamento = get_object_or_404(Equipamento, id=equipamento_id)

    # Verifica se o equipamento pertence ao utilizador
    if equipamento.resp_utilizador != request.user:
        messages.error(request, "Este equipamento não está sob sua responsabilidade.")
        return redirect("gestao:detalhe_equipamento", pk=equipamento_id)

    # Verifica se já existe um movimento pendente para este equipamento
    movimento_pendente = Movimento.objects.filter(
        equipamento=equipamento, estado_movimento=Movimento.EstadoMovimento.PENDENTE
    ).exists()

    if movimento_pendente:
        messages.error(
            request,
            "Já existe um movimento pendente para este equipamento. Aguarde a sua resolução.",
        )
        return redirect("gestao:detalhe_equipamento", pk=equipamento_id)

    # Verifica se armazém está disponível
    armazem_default = Armazem.objects.first()
    if not armazem_default:
        messages.error(request, "Não existe armazém disponivel.")
        return redirect("gestao:detalhe_equipamento", pk=equipamento_id)

    try:
        with transaction.atomic():
            movimento = Movimento.objects.create(
                equipamento=equipamento,
                destino_armazem=armazem_default,
                origem_utilizador=request.user,
            )

            messages.success(
                request,
                f"Devolução do equipamento {equipamento.nome} aguarda aprovação.",
            )

    except ValidationError as e:
        messages.error(request, f"Erro: {e}")
    except Exception as e:
        messages.error(request, f"Erro: {e}")

    return redirect("gestao:detalhe_equipamento", pk=equipamento_id)


@login_required
@staff_required
def lista_devolucoes_armazem(request):
    devolucoes = Movimento.objects.filter(
        estado_movimento=Movimento.EstadoMovimento.PENDENTE,
        destino_armazem__isnull=False,
    ).select_related("equipamento", "origem_utilizador")

    ordenar_por = request.GET.get("ordenar", "data")
    direcao = request.GET.get("direcao", "asc")

    mapa_ordenacao = {
        "equipamento": "equipamento__nome",
        "usuario": "origem_utilizador__username",
        "data": "data_criacao",
    }

    campo_bd = mapa_ordenacao.get(ordenar_por, "data_criacao")

    if direcao == "desc":
        campo_bd = f"-{campo_bd}"

    devolucoes = devolucoes.order_by(campo_bd)

    paginator = Paginator(devolucoes, 5)  # 5 por página
    page = request.GET.get("page")
    try:
        devolucoes_paginadas = paginator.page(page)
    except PageNotAnInteger:
        devolucoes_paginadas = paginator.page(1)
    except EmptyPage:
        devolucoes_paginadas = paginator.page(paginator.num_pages)

    context = {
        "devolucoes": devolucoes_paginadas,
        "ordenar_por": ordenar_por,
        "direcao": direcao,
    }

    return render(
        request,
        "gestao/movimentos/lista_devolucoes.html",
        context,
    )


@login_required
def router_qr_scan(request, pk):
    """Recebe o scan do QR Code e redireciona para a página correta."""

    equipamento = get_object_or_404(Equipamento, pk=pk)

    movimento_pendente = Movimento.objects.filter(
        equipamento=equipamento, estado_movimento=Movimento.EstadoMovimento.PENDENTE
    ).first()

    if movimento_pendente:
        # Se houver movimento pendente, redireciona para a decisão do movimento
        return redirect("gestao:decidir_movimento", pk=movimento_pendente.id)
    else:
        # Caso contrário, redireciona para o detalhe do equipamento
        return redirect("gestao:detalhe_equipamento", pk=equipamento.pk)
