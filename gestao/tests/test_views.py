from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.utils import timezone
from datetime import timedelta
from gestao.models import Equipamento, Categoria, Armazem, Movimento
import datetime
from unittest.mock import patch
from django.core.exceptions import ValidationError

User = get_user_model()


class AuthenticationViewsTest(TestCase):

    def setUp(self):

        self.client = Client()
        self.username = "testuser"
        self.password = "senha_segura_123"
        self.user = User.objects.create_user(
            username=self.username, password=self.password
        )

        try:
            self.url_login = reverse("gestao:login")
            self.url_logout = reverse("gestao:logout")
            self.url_home = reverse("gestao:home")
        except Exception:
            self.url_login = "/gestao/login/"
            self.url_logout = "/gestao/logout/"
            self.url_home = "/gestao/home/"

    def test_login_page_load(self):
        """GET request deve carregar a página de login com o formulário."""
        response = self.client.get(self.url_login)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "gestao/authentication/login.html")
        self.assertIn("form", response.context)

    def test_login_sucesso(self):
        """POST com credenciais válidas deve logar e redirecionar para home."""
        data = {"username": self.username, "password": self.password}
        response = self.client.post(self.url_login, data)

        self.assertRedirects(response, self.url_home)

        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_falha_senha_errada(self):
        """POST com credenciais inválidas não deve logar e deve retornar erros."""
        data = {"username": self.username, "password": "senha_errada"}
        response = self.client.post(self.url_login, data)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "gestao/authentication/login.html")

        form = response.context["form"]
        self.assertFalse(form.is_valid())
        self.assertTrue(form.errors)

        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_falha_usuario_inexistente(self):
        """POST com usuário que não existe."""
        data = {"username": "usuario_fantasma", "password": "qualquer_senha"}
        response = self.client.post(self.url_login, data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["form"].is_valid())
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_sucesso(self):
        """Acesso à view de logout deve encerrar a sessão."""

        self.client.login(username=self.username, password=self.password)

        self.assertIn("_auth_user_id", self.client.session)

        response = self.client.get(self.url_logout)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "gestao/authentication/logout.html")

        self.assertNotIn("_auth_user_id", self.client.session)


class HomeViewTest(TestCase):

    def setUp(self):

        self.client = Client()
        self.user_main = User.objects.create_user(
            username="main_user", password="password"
        )
        self.user_other = User.objects.create_user(
            username="other_user", password="password"
        )

        self.armazem = Armazem.objects.create(nome="Armazém Central")
        self.categoria = Categoria.objects.create(nome="TI")

        try:
            self.url = reverse("gestao:home")
        except Exception:
            self.url = "/gestao/home/"

    def test_redirecionamento_se_nao_autenticado(self):
        """Se o utilizador não estiver logado, deve ser redirecionado para o login."""
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            response.url.startswith("/accounts/login/") or "login" in response.url
        )

    def test_carregamento_pagina_sucesso(self):
        """Se autenticado, a página carrega com status 200 e template correto."""
        self.client.login(username="main_user", password="password")
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "gestao/home.html")

    def test_contexto_equipamentos_em_posse(self):
        """Verifica se 'equipamentos_em_posse' traz apenas os do utilizador logado."""
        self.client.login(username="main_user", password="password")

        eq_user = Equipamento.objects.create(
            nome="PC do Main",
            numero_serie="SN1",
            categoria=self.categoria,
            resp_utilizador=self.user_main,
            estado_equipamento="em_uso",
        )

        eq_other = Equipamento.objects.create(
            nome="PC do Other",
            numero_serie="SN2",
            categoria=self.categoria,
            resp_utilizador=self.user_other,
            estado_equipamento="em_uso",
        )

        eq_armazem = Equipamento.objects.create(
            nome="PC Livre",
            numero_serie="SN3",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            estado_equipamento="disponivel",
        )

        response = self.client.get(self.url)
        ctx_equips = response.context["equipamentos_em_posse"]

        self.assertIn(eq_user, ctx_equips)
        self.assertNotIn(eq_other, ctx_equips)
        self.assertNotIn(eq_armazem, ctx_equips)


class EquipamentoViewsTest(TestCase):

    def setUp(self):
        self.client = Client()

        self.user_staff = User.objects.create_user(
            username="staff_user", password="pw", is_staff=True
        )
        self.user_comum = User.objects.create_user(
            username="common_user", password="pw", is_staff=False
        )

        self.armazem = Armazem.objects.create(nome="Armazém Teste")
        self.categoria = Categoria.objects.create(nome="TI")
        self.categoria2 = Categoria.objects.create(nome="Mobiliário")

        self.eq_disponivel = Equipamento.objects.create(
            nome="Laptop Dell",
            numero_serie="SN001",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            estado_equipamento=Equipamento.EstadoEquipamento.DISPONIVEL,
            data_aquisicao=timezone.now(),
        )

        self.eq_em_uso = Equipamento.objects.create(
            nome="Cadeira Office",
            numero_serie="SN002",
            categoria=self.categoria2,
            resp_utilizador=self.user_comum,
            estado_equipamento=Equipamento.EstadoEquipamento.EM_USO,
            data_aquisicao=timezone.now() - timedelta(days=10),
        )

        self.eq_manutencao = Equipamento.objects.create(
            nome="Projetor Quebrado",
            numero_serie="SN003",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            estado_equipamento=Equipamento.EstadoEquipamento.MANUTENCAO,
            data_aquisicao=timezone.now(),
        )

    def test_lista_equipamentos_acesso_restrito(self):
        """Apenas staff pode ver a lista geral. User comum deve ser redirecionado."""
        url = reverse("gestao:lista_equipamentos")

        self.client.login(username="common_user", password="pw")
        response = self.client.get(url)

        self.assertRedirects(response, reverse("gestao:home"))

        self.client.login(username="staff_user", password="pw")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_lista_equipamentos_filtros(self):
        """Testa se os filtros de pesquisa e categoria funcionam."""
        self.client.login(username="staff_user", password="pw")
        url = reverse("gestao:lista_equipamentos")

        response = self.client.get(url, {"categoria": self.categoria.id})
        equips = response.context["equipamentos"]
        self.assertIn(self.eq_disponivel, equips)
        self.assertIn(self.eq_manutencao, equips)
        self.assertNotIn(self.eq_em_uso, equips)

        response = self.client.get(url, {"estado": "em_uso"})
        equips = response.context["equipamentos"]
        self.assertIn(self.eq_em_uso, equips)
        self.assertNotIn(self.eq_disponivel, equips)

        response = self.client.get(url, {"search": "Quebrado"})
        equips = response.context["equipamentos"]
        self.assertIn(self.eq_manutencao, equips)
        self.assertNotIn(self.eq_disponivel, equips)

    def test_lista_equipamentos_filtros_datas(self):
        """Testa a filtragem por intervalo de datas de aquisição."""
        self.client.login(username="staff_user", password="pw")
        url = reverse("gestao:lista_equipamentos")
        agora = timezone.now()

        # Configurar datas para teste
        data_antiga = agora - timedelta(days=360)
        data_meio = agora - timedelta(days=180)
        data_recente = agora - timedelta(days=5)

        # Criar equipamentos com datas específicas
        eq_antigo = Equipamento.objects.create(
            nome="PC Antigo",
            numero_serie="DT-01",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            data_aquisicao=data_antiga,
        )
        eq_meio = Equipamento.objects.create(
            nome="PC Meio",
            numero_serie="DT-02",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            data_aquisicao=data_meio,
        )
        eq_recente = Equipamento.objects.create(
            nome="PC Novo",
            numero_serie="DT-03",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            data_aquisicao=data_recente,
        )

        str_meio = data_meio.strftime("%Y-%m-%d")
        str_antiga = data_antiga.strftime("%Y-%m-%d")

        # Teste A: Filtrar a partir de Junho (Inicio)
        # Deve excluir o antigo
        response = self.client.get(url, {"data_aquisicao_inicio": str_meio})
        equips = response.context["equipamentos"]

        self.assertIn(eq_meio, equips)  # Data igual ao filtro (GTE) -> Inclui
        self.assertIn(eq_recente, equips)  # Data maior -> Inclui
        self.assertNotIn(eq_antigo, equips)  # Data menor -> Exclui

        # Teste B: Filtrar até Junho (Fim)
        # Deve excluir o recente
        response = self.client.get(url, {"data_aquisicao_fim": str_meio})
        equips = response.context["equipamentos"]

        self.assertIn(eq_antigo, equips)  # Data menor -> Inclui
        self.assertIn(eq_meio, equips)  # Data igual -> Inclui
        self.assertNotIn(eq_recente, equips)  # Data maior -> Exclui

        # Teste C: Intervalo Fechado (Janeiro a Novembro)
        # Deve incluir antigo e meio, excluir recente
        response = self.client.get(
            url,
            {"data_aquisicao_inicio": str_antiga, "data_aquisicao_fim": str_meio},
        )
        equips = response.context["equipamentos"]

        self.assertIn(eq_antigo, equips)
        self.assertIn(eq_meio, equips)
        self.assertNotIn(eq_recente, equips)

    def test_lista_equipamentos_estatisticas(self):
        """Verifica se os contadores (totais, disponíveis, etc) estão corretos."""
        self.client.login(username="staff_user", password="pw")
        url = reverse("gestao:lista_equipamentos")

        response = self.client.get(url)
        context = response.context

        self.assertEqual(context["total_equipamentos"], 3)
        self.assertEqual(context["disponiveis"], 1)
        self.assertEqual(context["em_uso"], 1)
        self.assertEqual(context["manutencao"], 1)
        self.assertEqual(context["obsoletos"], 0)

    def test_detalhe_equipamento_visualizacao(self):
        """Carrega detalhe do equipamento com sucesso."""
        self.client.login(username="common_user", password="pw")
        url = reverse("gestao:detalhe_equipamento", kwargs={"pk": self.eq_em_uso.pk})

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["equipamento"], self.eq_em_uso)

    def test_detalhe_equipamento_logica_devolucao(self):
        """Verifica a flag 'pode_devolver'."""
        self.client.login(username="common_user", password="pw")
        url = reverse("gestao:detalhe_equipamento", kwargs={"pk": self.eq_em_uso.pk})

        response = self.client.get(url)
        self.assertTrue(response.context["pode_devolver"])

        Movimento.objects.create(
            equipamento=self.eq_em_uso,
            origem_utilizador=self.user_comum,
            destino_armazem=self.armazem,
            estado_movimento=Movimento.EstadoMovimento.PENDENTE,
        )
        response = self.client.get(url)
        self.assertFalse(response.context["pode_devolver"])

    def test_detalhe_404_se_nao_existir(self):
        self.client.login(username="staff_user", password="pw")
        url = reverse("gestao:detalhe_equipamento", kwargs={"pk": 9999})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_create_view_permissao(self):
        """Apenas Staff pode criar."""
        url = reverse("gestao:novo_equipamento")

        self.client.login(username="common_user", password="pw")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

        self.client.login(username="staff_user", password="pw")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_create_view_post_sucesso(self):
        """Criação bem sucedida de equipamento."""
        self.client.login(username="staff_user", password="pw")
        url = reverse("gestao:novo_equipamento")

        data = {
            "nome": "Novo PC",
            "numero_serie": "SN-NEW-99",
            "categoria": self.categoria.id,
            "estado_equipamento": "disponivel",
        }

        response = self.client.post(url, data)

        self.assertRedirects(response, reverse("gestao:lista_equipamentos"))

        self.assertTrue(Equipamento.objects.filter(numero_serie="SN-NEW-99").exists())

    def test_update_view_campos_desabilitados(self):
        """Verifica se os campos de responsável estão desabilitados no form."""
        self.client.login(username="staff_user", password="pw")
        url = reverse("gestao:editar_equipamento", kwargs={"pk": self.eq_disponivel.pk})

        response = self.client.get(url)
        form = response.context["form"]

        self.assertTrue(form.fields["resp_armazem"].disabled)
        self.assertTrue(form.fields["resp_utilizador"].disabled)

    def test_update_view_post(self):
        """Atualização bem sucedida."""
        self.client.login(username="staff_user", password="pw")
        url = reverse("gestao:editar_equipamento", kwargs={"pk": self.eq_disponivel.pk})

        data = {
            "nome": "Laptop Dell Editado",
            "numero_serie": self.eq_disponivel.numero_serie,
            "categoria": self.categoria.id,
            "estado_equipamento": "disponivel",
        }

        response = self.client.post(url, data)
        self.assertRedirects(
            response,
            reverse("gestao:detalhe_equipamento", kwargs={"pk": self.eq_disponivel.pk}),
        )

        self.eq_disponivel.refresh_from_db()
        self.assertEqual(self.eq_disponivel.nome, "Laptop Dell Editado")

    def test_meus_equipamentos_filtro_usuario(self):
        """Utilizador só vê os seus próprios equipamentos."""
        self.client.login(username="common_user", password="pw")
        url = reverse("gestao:meus_equipamentos")

        response = self.client.get(url)
        equips = response.context["equipamentos"]

        self.assertIn(self.eq_em_uso, equips)

        self.assertNotIn(self.eq_disponivel, equips)
        self.assertNotIn(self.eq_manutencao, equips)

    def test_meus_equipamentos_search(self):
        """Busca dentro dos meus equipamentos."""
        self.client.login(username="common_user", password="pw")
        url = reverse("gestao:meus_equipamentos")

        eq_extra = Equipamento.objects.create(
            nome="Monitor Samsung",
            numero_serie="SN-MON",
            categoria=self.categoria,
            resp_utilizador=self.user_comum,
            estado_equipamento=Equipamento.EstadoEquipamento.EM_USO,
        )

        response = self.client.get(url, {"search": "Monitor"})
        equips = response.context["equipamentos"]

        self.assertIn(eq_extra, equips)
        self.assertNotIn(self.eq_em_uso, equips)


class MovimentoViewTest(TestCase):
    def setUp(self):
        self.client = Client()

        self.staff = User.objects.create_user("staff", password="pw", is_staff=True)
        self.user1 = User.objects.create_user("user1", password="pw")
        self.user2 = User.objects.create_user("user2", password="pw")

        self.armazem = Armazem.objects.create(nome="Armazem Central")
        self.categoria = Categoria.objects.create(nome="TI")

        self.equip_user = Equipamento.objects.create(
            nome="Laptop User",
            numero_serie="SN1",
            categoria=self.categoria,
            resp_utilizador=self.user1,
            estado_equipamento="em_uso",
        )

        self.equip_armazem = Equipamento.objects.create(
            nome="Laptop Stock",
            numero_serie="SN2",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            estado_equipamento="disponivel",
        )

    def test_lista_movimentos_acesso_e_filtros(self):
        """Testa permissão staff e filtros complexos de string (user_id vs armazem_id)."""
        self.client.login(username="user1", password="pw")
        response = self.client.get(reverse("gestao:lista_movimentos"))
        self.assertRedirects(response, reverse("gestao:home"))

        self.client.login(username="staff", password="pw")

        m1 = Movimento.objects.create(
            equipamento=self.equip_user,
            origem_utilizador=self.user1,
            destino_armazem=self.armazem,
        )
        m2 = Movimento.objects.create(
            equipamento=self.equip_armazem,
            origem_armazem=self.armazem,
            destino_utilizador=self.user2,
        )

        url = reverse("gestao:lista_movimentos")
        response = self.client.get(url, {"origem": f"user_{self.user1.id}"})
        self.assertIn(m1, response.context["movimentos"])
        self.assertNotIn(m2, response.context["movimentos"])

        response = self.client.get(url, {"origem": f"armazem_{self.armazem.id}"})
        self.assertIn(m2, response.context["movimentos"])
        self.assertNotIn(m1, response.context["movimentos"])

    def test_devolver_equipamento_fluxo(self):
        """Testa a lógica de devolução rápida."""
        self.client.login(username="user1", password="pw")

        url = reverse(
            "gestao:devolver_equipamento", kwargs={"equipamento_id": self.equip_user.id}
        )
        response = self.client.get(url)

        self.assertRedirects(
            response, reverse("gestao:detalhe_equipamento", args=[self.equip_user.id])
        )

        mov = Movimento.objects.filter(
            equipamento=self.equip_user, estado_movimento="pendente"
        ).first()
        self.assertIsNotNone(mov)
        self.assertEqual(mov.destino_armazem, self.armazem)

        response = self.client.get(url)
        messages = list(get_messages(response.wsgi_request))
        self.assertIn("Já existe um movimento pendente", str(messages[0]))

    def test_novo_movimento_validacoes(self):
        """Testa criação manual de movimento e validação de equipamento bloqueado."""
        self.client.login(username="staff", password="pw")

        self.equip_armazem.estado_equipamento = "manutencao"
        self.equip_armazem.save()

        url = reverse(
            "gestao:novo_movimento",
            kwargs={"equipamento_id": self.equip_armazem.id},
        )
        response = self.client.get(url)

        messages = list(get_messages(response.wsgi_request))
        self.assertIn("não pode ser movimentado", str(messages[0]))

    def test_decidir_movimento_aprovar(self):
        """Testa aprovação de movimento (User1 -> User2)."""

        mov = Movimento.objects.create(
            equipamento=self.equip_user,
            origem_utilizador=self.user1,
            destino_utilizador=self.user2,
            estado_movimento="pendente",
        )

        self.client.login(username="user2", password="pw")
        url = reverse("gestao:decidir_movimento", kwargs={"pk": mov.pk})

        response = self.client.post(url, {"acao": "aprovar"})

        self.assertRedirects(response, reverse("gestao:home"))
        mov.refresh_from_db()
        self.assertEqual(mov.estado_movimento, "aprovado")
        self.equip_user.refresh_from_db()
        self.assertEqual(self.equip_user.resp_utilizador, self.user2)

    def test_decidir_movimento_permissao_negada(self):
        """User1 não pode aprovar um movimento destinado ao User2."""
        mov = Movimento.objects.create(
            equipamento=self.equip_user,
            origem_utilizador=self.user1,
            destino_utilizador=self.user2,
            estado_movimento="pendente",
        )

        self.client.login(username="user1", password="pw")
        url = reverse("gestao:decidir_movimento", kwargs={"pk": mov.pk})

        response = self.client.post(url, {"acao": "aprovar"})

        self.assertRedirects(response, reverse("gestao:home"), target_status_code=200)
        mov.refresh_from_db()
        self.assertEqual(mov.estado_movimento, "pendente")


class GestaoArmazemViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.staff = User.objects.create_user("staff", password="pw", is_staff=True)
        self.user = User.objects.create_user("user", password="pw", is_staff=False)
        self.armazem = Armazem.objects.create(nome="Principal")
        self.categoria = Categoria.objects.create(nome="TI")

    def test_gestao_armazem_acesso(self):
        """Apenas staff acessa."""
        self.client.login(username="user", password="pw")
        response = self.client.get(reverse("gestao:gestao_armazem"))
        self.assertNotEqual(response.status_code, 200)

        self.client.login(username="staff", password="pw")
        response = self.client.get(reverse("gestao:gestao_armazem"))
        self.assertEqual(response.status_code, 200)

    def test_gestao_armazem_contexto(self):
        """Verifica se carrega as 2 listas: stock e devoluções."""
        self.client.login(username="staff", password="pw")

        eq = Equipamento.objects.create(
            nome="PC",
            numero_serie="A",
            categoria=self.categoria,
            resp_armazem=self.armazem,
        )

        eq_user = Equipamento.objects.create(
            nome="Mouse",
            numero_serie="B",
            categoria=self.categoria,
            resp_utilizador=self.user,
        )
        mov_dev = Movimento.objects.create(
            equipamento=eq_user,
            origem_utilizador=self.user,
            destino_armazem=self.armazem,
            estado_movimento="pendente",
        )

        response = self.client.get(reverse("gestao:gestao_armazem"))
        ctx = response.context

        self.assertIn(eq, ctx["equipamentos_em_stock"])
        self.assertIn(mov_dev, ctx["devolucoes_pendentes"])


class CoverageGapViewTest(TestCase):
    def setUp(self):
        self.client = Client()

        # Users
        self.staff = User.objects.create_user("staff_gap", password="pw", is_staff=True)
        self.user = User.objects.create_user("user_gap", password="pw")
        self.other_user = User.objects.create_user("other_gap", password="pw")

        # Setup
        self.armazem = Armazem.objects.create(nome="Armazém Gap")
        self.categoria = Categoria.objects.create(nome="Cat Gap")

        self.equipamento = Equipamento.objects.create(
            nome="Eq Gap",
            numero_serie="GAP-001",
            categoria=self.categoria,
            resp_utilizador=self.user,
            estado_equipamento="em_uso",
        )

    def test_lista_movimentos_filtros_completos(self):
        """Cobre filtros de Estado, Destino e Datas"""
        self.client.login(username="staff_gap", password="pw")
        url = reverse("gestao:lista_movimentos")

        agora = timezone.now()

        # Criar dados
        m_pendente = Movimento.objects.create(
            equipamento=self.equipamento,
            origem_utilizador=self.user,
            destino_armazem=self.armazem,
            estado_movimento="pendente",
        )
        m_pendente.data_criacao = agora
        m_pendente.save()

        m_aprovado = Movimento.objects.create(
            equipamento=self.equipamento,
            origem_utilizador=self.user,
            destino_utilizador=self.other_user,
        )
        # Forçar data antiga no aprovado
        m_aprovado.estado_movimento = "aprovado"
        m_aprovado.data_criacao = agora - timedelta(days=10)
        m_aprovado.save()

        # Filtro Estado
        resp = self.client.get(url, {"estado": "pendente"})
        self.assertIn(m_pendente, resp.context["movimentos"])
        self.assertNotIn(m_aprovado, resp.context["movimentos"])

        # Filtro Destino (User vs Armazem)
        resp = self.client.get(url, {"destino": f"armazem_{self.armazem.id}"})
        self.assertIn(m_pendente, resp.context["movimentos"])

        resp = self.client.get(url, {"destino": f"user_{self.other_user.id}"})
        self.assertIn(m_aprovado, resp.context["movimentos"])

        # Filtro Data
        data_str = agora.strftime("%Y-%m-%d")
        resp = self.client.get(url, {"data_inicio": data_str, "data_fim": data_str})
        self.assertIn(m_pendente, resp.context["movimentos"])  # Criado hoje
        self.assertNotIn(m_aprovado, resp.context["movimentos"])  # Criado há 10 dias

    def test_gestao_armazem_paginacao_edge_cases(self):
        """Cobre o except PageNotAnInteger e EmptyPage."""
        self.client.login(username="staff_gap", password="pw")
        url = reverse("gestao:gestao_armazem")

        # Criar 6 equipamentos para forçar paginação (5 na view)
        for i in range(6):
            Equipamento.objects.create(
                nome=f"EqStock {i}",
                numero_serie=f"STK-{i}",
                resp_armazem=self.armazem,
                categoria=self.categoria,
            )

        # Caso 1: Page Not An Integer (deve retornar pag 1)
        resp = self.client.get(url, {"page": "texto"})
        self.assertEqual(resp.context["equipamentos_em_stock"].number, 1)

        # Caso 2: Empty Page (deve retornar última página)
        resp = self.client.get(url, {"page": "999"})
        self.assertEqual(resp.context["equipamentos_em_stock"].number, 2)

    def test_decidir_movimento_erros_e_permissoes(self):
        """Cobre validações do decorator @pode_decidir_movimento."""
        mov = Movimento.objects.create(
            equipamento=self.equipamento,
            origem_utilizador=self.user,
            destino_utilizador=self.other_user,
            estado_movimento="pendente",
        )
        url = reverse("gestao:decidir_movimento", kwargs={"pk": mov.pk})

        # Caso A: User tentando decidir movimento que não é para ele
        self.client.login(username="user_gap", password="pw")  # É origem, não destino
        resp = self.client.get(url)
        self.assertRedirects(resp, reverse("gestao:home"))
        msgs = list(get_messages(resp.wsgi_request))
        self.assertIn("Não tem permissão", str(msgs[0]))

        # Caso B: Movimento já resolvido
        mov.estado_movimento = "aprovado"
        mov.save()
        self.client.login(
            username="other_gap", password="pw"
        )  # Sou destino (ok), mas já resolvido
        resp = self.client.get(url)
        self.assertRedirects(resp, reverse("gestao:home"))
        msgs = list(get_messages(resp.wsgi_request))
        self.assertIn("já foi resolvido", str(msgs[0]))

    def test_decidir_movimento_post_acoes_invalidas(self):
        """Cobre a ação 'rejeitar' e o bloco 'else' de ação inválida."""
        mov = Movimento.objects.create(
            equipamento=self.equipamento,
            origem_utilizador=self.user,
            destino_utilizador=self.other_user,
            estado_movimento="pendente",
        )
        url = reverse("gestao:decidir_movimento", kwargs={"pk": mov.pk})
        self.client.login(username="other_gap", password="pw")

        # Ação Rejeitar
        resp = self.client.post(url, {"acao": "rejeitar"})
        mov.refresh_from_db()
        self.assertEqual(mov.estado_movimento, "rejeitado")

        # Ação Inválida (Else block)
        mov.estado_movimento = "pendente"  # reset para teste
        mov.save()
        resp = self.client.post(url, {"acao": "hacker"})
        msgs = list(get_messages(resp.wsgi_request))
        found_msg = any("Ação inválida" in str(m) for m in msgs)

        self.assertTrue(
            found_msg,
            f"A mensagem 'Ação inválida' não foi encontrada. Mensagens recebidas: {msgs}",
        )

    def test_devolver_equipamento_erros(self):
        """Cobre tentativas de devolver equipamento alheio ou sem armazém."""
        url = reverse(
            "gestao:devolver_equipamento",
            kwargs={"equipamento_id": self.equipamento.id},
        )

        # Erro 1: Não é o responsável
        self.client.login(username="other_gap", password="pw")
        resp = self.client.get(url)
        msgs = list(get_messages(resp.wsgi_request))
        self.assertIn("não está sob sua responsabilidade", str(msgs[0]))

        # Erro 2: Não existe armazém (Blocker fatal)
        self.client.login(username="user_gap", password="pw")
        Armazem.objects.all().delete()  # Apagar todos armazéns
        resp = self.client.get(url)
        msgs = list(get_messages(resp.wsgi_request))
        found_msg = any("Não existe armazém" in str(m) for m in msgs)

        self.assertTrue(
            found_msg,
            f"Mensagem 'Não existe armazém' não encontrada. Mensagens recebidas: {msgs}",
        )

    def test_views_esquecidas(self):
        """Testa carregamento básico de views que não tinham testes."""
        self.client.login(username="staff_gap", password="pw")

        # Lista Movimentos Pendentes
        resp = self.client.get(reverse("gestao:lista_pendentes"))
        self.assertEqual(resp.status_code, 200)

        # Movimentos de um Equipamento
        resp = self.client.get(
            reverse(
                "gestao:movimentos_equipamento",
                kwargs={"equipamento_id": self.equipamento.id},
            )
        )
        self.assertEqual(resp.status_code, 200)

        # Lista Devoluções (Staff only)
        resp = self.client.get(reverse("gestao:lista_devolucoes_armazem"))
        self.assertEqual(resp.status_code, 200)

    def test_novo_movimento_post_validation_error(self):
        """
        Simula um erro de validação durante o POST para acionar o bloco 'except ValidationError'.
        Cenário: User tenta mover equipamento de outra pessoa (bloqueado no manager).
        """
        eq_other = Equipamento.objects.create(
            nome="Eq Other",
            numero_serie="X99",
            categoria=self.categoria,
            resp_utilizador=self.other_user,
            estado_equipamento="em_uso",
        )

        self.client.login(
            username="user_gap", password="pw"
        )  # Tenta mover eq do 'other_gap'
        url = reverse("gestao:novo_movimento", kwargs={"equipamento_id": eq_other.id})

        data = {"equipamento": eq_other.id, "destino_armazem": self.armazem.id}

        # O manager 'criar_com_regras_negocio' vai lançar ValidationError
        # A view deve capturar e adicionar msg de erro
        resp = self.client.post(url, data, follow=True)
        msgs = list(get_messages(resp.wsgi_request))

        # Verifica se caiu no except ValidationError
        found_error = any("Não tem permissão" in str(m) for m in msgs)
        self.assertTrue(
            found_error, "Deveria ter capturado o ValidationError e mostrado a mensagem"
        )

    def test_devolver_equipamento_generic_exception(self):
        """Simula erro inesperado no banco de dados durante devolução."""
        from django.db import transaction

        self.client.login(username="user_gap", password="pw")
        url = reverse(
            "gestao:devolver_equipamento",
            kwargs={"equipamento_id": self.equipamento.id},
        )

        # Mock para forçar o erro no create do Movimento
        from unittest.mock import patch

        with patch("gestao.models.Movimento.objects.create") as mock_create:
            mock_create.side_effect = Exception("Erro Fatal de Banco")

            resp = self.client.get(url, follow=True)
            msgs = list(get_messages(resp.wsgi_request))
            self.assertIn("Erro Fatal de Banco", str(msgs[0]))

    def test_novo_movimento_bloqueio_pendente_existente(self):
        self.client.login(username="staff_gap", password="pw")

        # 1. Criar um movimento pendente prévio
        Movimento.objects.create(
            equipamento=self.equipamento,
            origem_utilizador=self.user,
            destino_armazem=self.armazem,
            estado_movimento="pendente",
        )

        # 2. Tentar acessar a página de novo movimento para este equipamento
        url = reverse(
            "gestao:novo_movimento", kwargs={"equipamento_id": self.equipamento.id}
        )
        resp = self.client.get(url)

        # 3. Deve redirecionar para o histórico de movimentos desse equipamento
        expected_url = reverse(
            "gestao:movimentos_equipamento",
            kwargs={"equipamento_id": self.equipamento.id},
        )
        self.assertRedirects(resp, expected_url)

        # 4. Verificar mensagem de erro
        msgs = list(get_messages(resp.wsgi_request))
        self.assertTrue(any("Já existe um movimento pendente" in str(m) for m in msgs))

    def test_novo_movimento_post_sucesso_com_equipamento_id(self):
        self.client.login(username="user_gap", password="pw")

        # Equipamento sob minha responsabilidade (para passar nas regras de negócio)
        self.equipamento.resp_utilizador = self.user
        self.equipamento.resp_armazem = None
        self.equipamento.save()

        url = reverse(
            "gestao:novo_movimento", kwargs={"equipamento_id": self.equipamento.id}
        )
        data = {"destino_armazem": self.armazem.id}

        resp = self.client.post(url, data)

        # Deve redirecionar para DETALHE do equipamento
        expected_url = reverse(
            "gestao:detalhe_equipamento", kwargs={"pk": self.equipamento.id}
        )
        self.assertRedirects(resp, expected_url)

        msgs = list(get_messages(resp.wsgi_request))
        self.assertTrue(any("Movimento criado com sucesso" in str(m) for m in msgs))

    def test_novo_movimento_post_sucesso_sem_equipamento_id(self):
        self.client.login(username="staff_gap", password="pw")

        # Equipamento sob minha responsabilidade
        self.equipamento.resp_utilizador = self.user
        self.equipamento.resp_armazem = None
        self.equipamento.save()

        # URL GERAL (sem ID)
        url = reverse("gestao:novo_movimento_geral")

        # No form geral, temos de enviar o ID do equipamento
        data = {"equipamento": self.equipamento.id, "destino_armazem": self.armazem.id}

        resp = self.client.post(url, data)

        # Deve redirecionar para LISTA DE MOVIMENTOS
        expected_url = reverse("gestao:lista_movimentos")
        self.assertRedirects(resp, expected_url)

    def test_novo_movimento_exception_generica(self):
        from unittest.mock import patch

        self.client.login(username="user_gap", password="pw")
        url = reverse(
            "gestao:novo_movimento", kwargs={"equipamento_id": self.equipamento.id}
        )
        data = {"destino_armazem": self.armazem.id}

        # Simulamos um erro fatal dentro do manager
        # Nota: O path do patch deve apontar para onde a classe Movimento está definida/importada
        with patch(
            "gestao.models.Movimento.objects.criar_com_regras_negocio"
        ) as mock_method:
            mock_method.side_effect = Exception("Erro Fatal de Sistema")

            resp = self.client.post(url, data)

            # Não deve crashar (500), deve voltar à página (200) com mensagem de erro
            self.assertEqual(resp.status_code, 200)

            msgs = list(get_messages(resp.wsgi_request))
            self.assertTrue(any("Ocorreu um erro inesperado" in str(m) for m in msgs))

    def test_paginacao_exceptions_todas_views(self):
        self.client.login(username="staff_gap", password="pw")

        # Lista de URLs com paginação
        urls = [
            reverse("gestao:lista_equipamentos"),
            reverse("gestao:meus_equipamentos"),
            reverse("gestao:lista_movimentos"),
            reverse("gestao:movimentos_equipamento", args=[self.equipamento.id]),
            reverse("gestao:lista_pendentes"),
            reverse("gestao:lista_devolucoes_armazem"),
        ]

        for url in urls:
            # Caso 1: Page Not An Integer (ex: ?page=lixo)
            resp = self.client.get(url, {"page": "lixo"})
            self.assertEqual(resp.status_code, 200, f"Falha em {url} com page=lixo")

            # Caso 2: Empty Page (ex: ?page=9999)
            resp = self.client.get(url, {"page": "9999"})
            self.assertEqual(resp.status_code, 200, f"Falha em {url} com page=9999")

    def test_novo_movimento_post_generic_exception(self):
        self.client.login(username="staff_gap", password="pw")

        url = reverse("gestao:novo_movimento_geral")
        data = {"equipamento": self.equipamento.id, "destino_armazem": self.armazem.id}

        # Patch no manager para lançar exceção genérica
        with patch(
            "gestao.models.Movimento.objects.criar_com_regras_negocio"
        ) as mock_criar:
            mock_criar.side_effect = Exception("Erro Fatal de Sistema Simulada")

            resp = self.client.post(url, data, follow=True)

            # Verifica se capturou a exceção e mostrou a mensagem
            messages = list(get_messages(resp.wsgi_request))
            self.assertTrue(
                any("Ocorreu um erro inesperado" in str(m) for m in messages)
            )

    def test_devolver_equipamento_sem_armazem(self):
        self.client.login(username="user_gap", password="pw")

        # Apagar todos os armazéns
        Armazem.objects.all().delete()

        url = reverse("gestao:devolver_equipamento", args=[self.equipamento.id])
        resp = self.client.get(url, follow=True)

        messages = list(get_messages(resp.wsgi_request))
        self.assertTrue(any("Não existe armazém" in str(m) for m in messages))

    def test_devolver_equipamento_validation_error(self):
        self.client.login(username="user_gap", password="pw")
        url = reverse("gestao:devolver_equipamento", args=[self.equipamento.id])

        # Forçar ValidationError no create do Movimento

        with patch("gestao.models.Movimento.objects.create") as mock_create:
            mock_create.side_effect = ValidationError("Erro de Validação Simulado")

            resp = self.client.get(url, follow=True)

            messages = list(get_messages(resp.wsgi_request))
            self.assertTrue(
                any("Erro de Validação Simulado" in str(m) for m in messages)
            )


class QRCodeRouterViewTest(TestCase):

    def setUp(self):
        # Setup básico
        self.user = User.objects.create_user(username="tester", password="password")
        self.armazem = Armazem.objects.create(nome="Armazém Central")
        self.categoria = Categoria.objects.create(nome="Geral")

        self.equipamento = Equipamento.objects.create(
            nome="Tablet Teste",
            numero_serie="TAB999",
            categoria=self.categoria,
            resp_armazem=self.armazem,
        )

    def test_scan_redireciona_detalhes_se_sem_movimentos(self):
        """
        Se scanear e NÃO houver movimentos pendentes,
        deve ir para detalhe_equipamento.
        """
        self.client.login(username="tester", password="password")
        url_scan = reverse("gestao:qr_scan", args=[self.equipamento.pk])
        url_detalhe = reverse("gestao:detalhe_equipamento", args=[self.equipamento.pk])

        response = self.client.get(url_scan)

        # AssertRedirects verifica o código 302 e o URL final
        self.assertRedirects(response, url_detalhe)

    def test_scan_redireciona_decisao_se_pendente(self):
        """
        Se scanear e HOUVER movimento pendente,
        deve ir para decidir_movimento.
        """
        self.client.login(username="tester", password="password")
        # Criar movimento pendente
        movimento = Movimento.objects.create(
            equipamento=self.equipamento,
            origem_armazem=self.armazem,
            destino_utilizador=self.user,
            estado_movimento=Movimento.EstadoMovimento.PENDENTE,
        )

        url_scan = reverse("gestao:qr_scan", args=[self.equipamento.pk])
        url_decisao = reverse("gestao:decidir_movimento", args=[movimento.pk])

        response = self.client.get(url_scan)

        self.assertRedirects(response, url_decisao)

    def test_view_detalhe_contexto_movimento(self):
        self.client.login(username="tester", password="password")

        movimento = Movimento.objects.create(
            equipamento=self.equipamento,
            origem_armazem=self.armazem,
            destino_utilizador=self.user,
            estado_movimento=Movimento.EstadoMovimento.PENDENTE,
        )

        url = reverse("gestao:detalhe_equipamento", args=[self.equipamento.pk])
        response = self.client.get(url)

        # Verifica se passou o objeto correto
        movimento_ctx = response.context["movimento_pendente"]
        self.assertIsInstance(movimento_ctx, Movimento)
        self.assertEqual(movimento_ctx.pk, movimento.pk)
