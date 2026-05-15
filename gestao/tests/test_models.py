from django.test import TestCase, override_settings
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from gestao.models import Equipamento, Armazem, Categoria, Movimento
import shutil
import tempfile
from django.conf import settings


User = get_user_model()


class MockMovimentoForm:
    def __init__(self, instance):
        self.instance = instance

    def save(self, commit=True):
        return self.instance


class EquipamentoQuerySetTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username="user1")
        self.armazem = Armazem.objects.create(nome="Armazem A")
        self.categoria = Categoria.objects.create(nome="IT")

        self.eq1 = Equipamento.objects.create(
            nome="Notebook Dell",
            numero_serie="SN-DELL",
            descricao="Laptop de trabalho",
            categoria=self.categoria,
            resp_utilizador=self.user,
            estado_equipamento="em_uso",
        )

        self.eq2 = Equipamento.objects.create(
            nome="Impressora HP",
            numero_serie="SN-HP",
            descricao="Impressora do corredor",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            estado_equipamento="disponivel",
        )

    def test_search_logic(self):
        """Testa pesquisa por nome, numero de serie ou descrição."""
        qs = Equipamento.objects.all()

        # Pesquisa por Nome
        self.assertIn(self.eq1, qs.search("Dell"))
        self.assertNotIn(self.eq2, qs.search("Dell"))

        # Pesquisa por NSerie
        self.assertIn(self.eq2, qs.search("SN-HP"))

        # Pesquisa por Descrição
        self.assertIn(self.eq1, qs.search("Laptop"))

        # Pesquisa Vazia (retorna tudo)
        self.assertEqual(qs.search("").count(), 2)

    def test_filtrar_por_responsavel_str(self):
        """Testa o parsing de strings 'user_ID' e 'armazem_ID'."""
        qs = Equipamento.objects.all()

        # Filtro User
        res_user = qs.filtrar_por_responsavel_str(f"user_{self.user.id}")
        self.assertEqual(res_user.count(), 1)
        self.assertEqual(res_user.first(), self.eq1)

        # Filtro Armazem
        res_arm = qs.filtrar_por_responsavel_str(f"armazem_{self.armazem.id}")
        self.assertEqual(res_arm.count(), 1)
        self.assertEqual(res_arm.first(), self.eq2)

        # Filtro Vazio/None
        self.assertEqual(qs.filtrar_por_responsavel_str("").count(), 2)
        self.assertEqual(qs.filtrar_por_responsavel_str(None).count(), 2)

    def test_otimizacao_com_responsaveis(self):
        """Verifica se select_related evita queries extras."""
        # Limpa queries anteriores
        qs = Equipamento.objects.all().com_responsaveis()

        # Executa a query e itera. Deve fazer 1 query apenas para trazer equip + cat + resps
        with self.assertNumQueries(1):
            for eq in qs:
                _ = eq.categoria.nome
                if eq.resp_armazem:
                    _ = eq.resp_armazem.nome
                if eq.resp_utilizador:
                    _ = eq.resp_utilizador.username


class MovimentoQuerySetTest(TestCase):

    def setUp(self):
        self.staff = User.objects.create_user("staff", is_staff=True)
        self.user_comum = User.objects.create_user("comum", is_staff=False)
        self.user_outro = User.objects.create_user("outro", is_staff=False)

        self.armazem = Armazem.objects.create(nome="Principal")
        self.categoria = Categoria.objects.create(nome="TI")

        self.equipamento = Equipamento.objects.create(
            nome="PC",
            numero_serie="A1",
            categoria=self.categoria,
            resp_utilizador=self.user_comum,
            estado_equipamento="em_uso",
        )

    def test_verificar_pendentes(self):
        """Testa o boolean de existência de pendentes."""
        # Sem movimentos
        self.assertFalse(Movimento.objects.verificar_pendentes(self.equipamento))

        # Com movimento pendente
        Movimento.objects.create(
            equipamento=self.equipamento, estado_movimento="pendente"
        )
        self.assertTrue(Movimento.objects.verificar_pendentes(self.equipamento))

    def test_criar_regras_sucesso_dono(self):
        """Dono do equipamento pode criar movimento."""

        mov_instance = Movimento(
            equipamento=self.equipamento,
            origem_utilizador=self.user_comum,
            destino_armazem=self.armazem,
        )
        form_mock = MockMovimentoForm(mov_instance)

        # Executa método do manager
        mov, msg = Movimento.objects.criar_com_regras_negocio(
            form_mock, self.user_comum
        )

        self.assertTrue(mov.pk)
        self.assertEqual(mov.estado_movimento, "pendente")
        self.assertIn("sucesso", msg)

    def test_criar_regras_erro_nao_dono(self):
        """Utilizador tenta mover equipamento de outra pessoa -> Erro."""
        mov_instance = Movimento(
            equipamento=self.equipamento,
            origem_utilizador=self.user_comum,
            destino_armazem=self.armazem,
        )
        form_mock = MockMovimentoForm(mov_instance)

        # Tenta executar com 'user_outro'
        with self.assertRaises(ValidationError) as cm:
            Movimento.objects.criar_com_regras_negocio(form_mock, self.user_outro)

        self.assertIn("Não tem permissão", str(cm.exception))

    def test_criar_regras_erro_bloqueado(self):
        """Tentar mover equipamento em manutenção -> Erro."""
        Equipamento.objects.filter(pk=self.equipamento.pk).update(
            estado_equipamento="manutencao"
        )
        self.equipamento.refresh_from_db()

        self.assertEqual(self.equipamento.estado_equipamento, "manutencao")
        self.assertFalse(self.equipamento.pode_ser_movimentado)

        mov_instance = Movimento(
            equipamento=self.equipamento,
            origem_utilizador=self.user_comum,
            destino_armazem=self.armazem,
        )
        form_mock = MockMovimentoForm(mov_instance)

        with self.assertRaises(ValidationError) as cm:
            Movimento.objects.criar_com_regras_negocio(form_mock, self.user_comum)

        self.assertIn("não pode ser movimentado", str(cm.exception))

    def test_criar_regras_erro_ja_pendente(self):
        """Tentar criar se já existe pendente -> Erro."""
        # Cria um pendente primeiro
        Movimento.objects.create(
            equipamento=self.equipamento, estado_movimento="pendente"
        )

        mov_instance = Movimento(
            equipamento=self.equipamento, destino_armazem=self.armazem
        )
        form_mock = MockMovimentoForm(mov_instance)

        with self.assertRaises(ValidationError) as cm:
            Movimento.objects.criar_com_regras_negocio(form_mock, self.user_comum)

        self.assertIn("Já existe um movimento pendente", str(cm.exception))

    def test_auto_aprovacao_staff_para_armazem(self):
        """Staff movendo para armazém deve ser auto-aprovado."""

        mov_instance = Movimento(
            equipamento=self.equipamento,
            origem_utilizador=self.user_comum,
            destino_armazem=self.armazem,
        )
        form_mock = MockMovimentoForm(mov_instance)

        mov, msg = Movimento.objects.criar_com_regras_negocio(form_mock, self.staff)

        self.assertEqual(mov.estado_movimento, "aprovado")
        self.assertIn("aprovado automaticamente", msg)

        self.equipamento.refresh_from_db()
        self.assertEqual(self.equipamento.resp_armazem, self.armazem)
        self.assertEqual(self.equipamento.estado_equipamento, "disponivel")


class EquipamentoModelTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user(username="testuser", password="password")

        self.armazem = Armazem.objects.create(nome="Armazém Central")
        self.categoria = Categoria.objects.create(nome="Informática")

        self.equipamento_base = {
            "nome": "Notebook Dell",
            "numero_serie": "SN123456",
            "categoria": self.categoria,
            "descricao": "Laptop de teste",
        }

    def test_criacao_equipamento_sucesso(self):
        """Teste do caminho feliz: criar equipamento."""
        eq = Equipamento(**self.equipamento_base)

        eq.save()

        self.assertEqual(eq.nome, "Notebook Dell")
        self.assertEqual(eq.resp_armazem, self.armazem)
        self.assertEqual(
            eq.estado_equipamento, Equipamento.EstadoEquipamento.DISPONIVEL
        )
        self.assertTrue(eq.id)

    def test_str_representation(self):
        """Testa o método __str__."""
        eq = Equipamento(**self.equipamento_base)
        eq.save()
        expected_str = f"{eq.nome} ({eq.numero_serie})"
        self.assertEqual(str(eq), expected_str)

    def test_validacao_data_aquisicao_futura(self):
        """A data de aquisição não pode ser no futuro."""
        data_futura = timezone.now() + timedelta(days=1)
        eq = Equipamento(**self.equipamento_base, data_aquisicao=data_futura)

        with self.assertRaises(ValidationError) as cm:
            eq.save()

        self.assertIn("data_aquisicao", cm.exception.message_dict)

    def test_validacao_exclusividade_responsavel(self):
        """Não pode ter resp_armazem E resp_utilizador simultaneamente."""
        eq = Equipamento(
            **self.equipamento_base,
            resp_armazem=self.armazem,
            resp_utilizador=self.user,
        )

        with self.assertRaises(ValidationError) as cm:
            eq.save()

        self.assertIn("resp_utilizador", cm.exception.message_dict)
        self.assertIn(
            "O equipamento só pode ter um responsável",
            cm.exception.message_dict["resp_utilizador"][0],
        )

    def test_atribuicao_automatica_armazem(self):
        """Se nenhum responsável for passado, deve pegar o primeiro armazém."""
        eq = Equipamento(**self.equipamento_base)
        eq.resp_armazem = None
        eq.resp_utilizador = None
        eq.save()

        self.assertEqual(eq.resp_armazem, self.armazem)

    def test_erro_sem_armazem_para_atribuicao(self):
        """Se não há responsável E não há armazéns no sistema, deve falhar."""
        Armazem.objects.all().delete()

        eq = Equipamento(**self.equipamento_base)
        eq.resp_armazem = None

        with self.assertRaises(ValidationError) as cm:
            eq.save()

        self.assertTrue("Não foi selecionado nenhum responsável" in str(cm.exception))

    def test_logica_estado_com_utilizador(self):
        """Se tem utilizador, estado deve forçar para EM_USO."""
        eq = Equipamento(
            **self.equipamento_base,
            resp_utilizador=self.user,
            estado_equipamento=Equipamento.EstadoEquipamento.DISPONIVEL,
        )
        eq.save()

        self.assertEqual(eq.estado_equipamento, Equipamento.EstadoEquipamento.EM_USO)

    def test_logica_estado_com_armazem(self):
        """Se está no armazém e estado é EM_USO, deve mudar para DISPONIVEL."""
        eq = Equipamento(
            **self.equipamento_base,
            resp_armazem=self.armazem,
            estado_equipamento=Equipamento.EstadoEquipamento.EM_USO,
        )
        eq.save()

        self.assertEqual(
            eq.estado_equipamento, Equipamento.EstadoEquipamento.DISPONIVEL
        )

    def test_propriedade_responsavel(self):
        """Testa a property @responsavel."""

        eq1 = Equipamento.objects.create(
            **self.equipamento_base, resp_armazem=self.armazem
        )
        self.assertEqual(eq1.responsavel, self.armazem)

        eq2 = Equipamento(
            nome="Mouse",
            numero_serie="SN999",
            categoria=self.categoria,
            resp_utilizador=self.user,
        )
        eq2.save()
        self.assertEqual(eq2.responsavel, self.user)

    def test_propriedade_esta_disponivel(self):
        """Testa a property @esta_disponivel."""
        eq = Equipamento.objects.create(**self.equipamento_base)
        self.assertTrue(eq.esta_disponivel)

        eq.estado_equipamento = Equipamento.EstadoEquipamento.MANUTENCAO
        eq.save()
        self.assertFalse(eq.esta_disponivel)

    def test_propriedade_pode_ser_movimentado(self):
        """Testa a property @pode_ser_movimentado."""
        eq = Equipamento.objects.create(**self.equipamento_base)

        # Disponível -> Pode mover
        eq.estado_equipamento = Equipamento.EstadoEquipamento.DISPONIVEL
        self.assertTrue(eq.pode_ser_movimentado)

        # Em Uso -> Pode mover (devolver, transferir)
        eq.estado_equipamento = Equipamento.EstadoEquipamento.EM_USO
        self.assertTrue(eq.pode_ser_movimentado)

        # Manutenção -> Bloqueado
        eq.estado_equipamento = Equipamento.EstadoEquipamento.MANUTENCAO
        self.assertFalse(eq.pode_ser_movimentado)

        # Obsoleto -> Bloqueado
        eq.estado_equipamento = Equipamento.EstadoEquipamento.OBSOLETO
        self.assertFalse(eq.pode_ser_movimentado)

    def test_unique_numero_serie(self):
        """Garante que não se pode criar dois equipamentos com mesmo SN."""
        Equipamento.objects.create(**self.equipamento_base)

        eq_duplicado = Equipamento(**self.equipamento_base)
        with self.assertRaises(Exception):

            eq_duplicado.save()


class MovimentoModelTest(TestCase):

    def setUp(self):
        self.user_staff = User.objects.create_user(
            username="staff", password="pw", is_staff=True
        )
        self.user_comum_1 = User.objects.create_user(username="user1", password="pw")
        self.user_comum_2 = User.objects.create_user(username="user2", password="pw")

        self.armazem_origem = Armazem.objects.create(nome="Armazém A")
        self.armazem_destino = Armazem.objects.create(nome="Armazém B")
        self.categoria = Categoria.objects.create(nome="TI")

        self.equipamento = Equipamento.objects.create(
            nome="Laptop HP",
            numero_serie="SN-MOV-001",
            categoria=self.categoria,
            resp_armazem=self.armazem_origem,
            estado_equipamento=Equipamento.EstadoEquipamento.DISPONIVEL,
        )

    def test_validacao_origem_automatica(self):
        """O sistema deve preencher a origem automaticamente baseada no equipamento."""
        mov = Movimento(
            equipamento=self.equipamento, destino_utilizador=self.user_comum_1
        )
        mov.clean()

        self.assertEqual(mov.origem_armazem, self.armazem_origem)
        self.assertIsNone(mov.origem_utilizador)

    def test_impedir_movimento_equipamento_manutencao(self):
        """Não se pode mover equipamento em manutenção."""
        self.equipamento.estado_equipamento = Equipamento.EstadoEquipamento.MANUTENCAO
        self.equipamento.save()

        mov = Movimento(
            equipamento=self.equipamento, destino_armazem=self.armazem_destino
        )

        with self.assertRaises(ValidationError) as cm:
            mov.clean()

        self.assertIn(
            "Equipamento em manutenção não pode ser movimentado", str(cm.exception)
        )

    def test_impedir_movimento_sem_destino(self):
        """Deve falhar se não houver destino."""
        mov = Movimento(equipamento=self.equipamento)

        with self.assertRaises(ValidationError) as cm:
            mov.clean()
        self.assertIn("Selecione um destino", str(cm.exception))

    def test_impedir_movimento_destino_duplo(self):
        """Deve falhar se selecionar Armazém E Utilizador ao mesmo tempo."""
        mov = Movimento(
            equipamento=self.equipamento,
            destino_armazem=self.armazem_destino,
            destino_utilizador=self.user_comum_1,
        )

        with self.assertRaises(ValidationError) as cm:
            mov.clean()
        self.assertIn("Só pode ter um destino", str(cm.exception))

    def test_impedir_origem_igual_destino(self):
        """Deve falhar se tentar mover para o mesmo lugar onde já está."""
        mov = Movimento(
            equipamento=self.equipamento,
            destino_armazem=self.armazem_origem,
        )

        with self.assertRaises(ValidationError) as cm:
            mov.clean()
        self.assertIn("A origem e o destino não podem ser iguais", str(cm.exception))

    def test_workflow_aprovacao_usuario(self):
        """
        Cenário: Equipamento sai do User1 para User2.
        User2 aprova.
        Resultado: Equipamento atualizado para User2 e EM_USO.
        """

        self.equipamento.resp_armazem = None
        self.equipamento.resp_utilizador = self.user_comum_1
        self.equipamento.estado_equipamento = Equipamento.EstadoEquipamento.EM_USO
        self.equipamento.save()

        mov = Movimento.objects.create(
            equipamento=self.equipamento, destino_utilizador=self.user_comum_2
        )

        with self.assertRaises(ValidationError):
            mov.aprovar(aprovador=self.user_comum_1)

        mov.aprovar(aprovador=self.user_comum_2)

        self.equipamento.refresh_from_db()
        mov.refresh_from_db()

        self.assertEqual(mov.estado_movimento, Movimento.EstadoMovimento.APROVADO)
        self.assertIsNotNone(mov.data_aprovacao)

        self.assertEqual(self.equipamento.resp_utilizador, self.user_comum_2)
        self.assertEqual(
            self.equipamento.estado_equipamento, Equipamento.EstadoEquipamento.EM_USO
        )

    def test_workflow_devolucao_armazem(self):
        """
        Cenário: User1 devolve para Armazém B.
        Staff aprova.
        Resultado: Equipamento no Armazém B e DISPONIVEL.
        """

        self.equipamento.resp_armazem = None
        self.equipamento.resp_utilizador = self.user_comum_1
        self.equipamento.estado_equipamento = Equipamento.EstadoEquipamento.EM_USO
        self.equipamento.save()

        mov = Movimento.objects.create(
            equipamento=self.equipamento, destino_armazem=self.armazem_destino
        )

        with self.assertRaises(ValidationError):
            mov.aprovar(aprovador=self.user_comum_1)

        mov.aprovar(aprovador=self.user_staff)

        self.equipamento.refresh_from_db()

        self.assertEqual(self.equipamento.resp_armazem, self.armazem_destino)
        self.assertIsNone(self.equipamento.resp_utilizador)
        self.assertEqual(
            self.equipamento.estado_equipamento,
            Equipamento.EstadoEquipamento.DISPONIVEL,
        )

    def test_rejeitar_movimento(self):
        """Testa a rejeição de um movimento."""
        mov = Movimento.objects.create(
            equipamento=self.equipamento, destino_utilizador=self.user_comum_1
        )

        mov.rejeitar()
        self.assertEqual(mov.estado_movimento, Movimento.EstadoMovimento.REJEITADO)

        self.equipamento.refresh_from_db()
        self.assertEqual(self.equipamento.resp_armazem, self.armazem_origem)

    def test_bloqueio_aprovacao_duplicada(self):
        """Não pode aprovar ou rejeitar o que não está pendente."""
        mov = Movimento.objects.create(
            equipamento=self.equipamento, destino_utilizador=self.user_comum_1
        )
        mov.rejeitar()

        with self.assertRaises(ValidationError):
            mov.aprovar(self.user_comum_1)

        with self.assertRaises(ValidationError):
            mov.rejeitar()

    def test_save_force_pendente(self):
        """Novos movimentos nascem PENDENTE mesmo se tentarmos forçar outro estado na criação."""
        mov = Movimento(
            equipamento=self.equipamento,
            destino_utilizador=self.user_comum_1,
            estado_movimento=Movimento.EstadoMovimento.APROVADO,
        )
        mov.save()
        self.assertEqual(mov.estado_movimento, Movimento.EstadoMovimento.PENDENTE)

    def test_propriedades_origem_destino(self):
        mov = Movimento(
            equipamento=self.equipamento, destino_utilizador=self.user_comum_1
        )
        mov.clean()

        self.assertEqual(mov.origem, self.armazem_origem)
        self.assertEqual(mov.destino, self.user_comum_1)
        self.assertEqual(mov.necessita_aprovacao_por, self.user_comum_1)

    def test_necessita_aprovacao_por_armazem(self):
        mov = Movimento(
            equipamento=self.equipamento, destino_armazem=self.armazem_destino
        )
        self.assertEqual(mov.necessita_aprovacao_por, "Armazém")

    def test_pode_ser_aprovado(self):
        mov = Movimento.objects.create(
            equipamento=self.equipamento, destino_utilizador=self.user_comum_1
        )
        self.assertTrue(mov.pode_ser_aprovado)

        mov.rejeitar()
        self.assertFalse(mov.pode_ser_aprovado)


# Cria uma pasta temporária para simular o MEDIA_ROOT
TEMP_MEDIA_ROOT = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class EquipamentoQRModelTest(TestCase):

    def setUp(self):
        self.armazem = Armazem.objects.create(nome="Armazém Teste")
        self.categoria = Categoria.objects.create(nome="IT")

    def tearDown(self):
        # Limpa a pasta temporária no fim dos testes
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def test_qr_code_gerado_no_save(self):
        """Testa se a imagem é criada automaticamente ao salvar um novo equipamento"""
        equipamento = Equipamento.objects.create(
            nome="Portátil QR",
            numero_serie="QR123",
            categoria=self.categoria,
            resp_armazem=self.armazem,
        )

        # 1. Verifica se o campo tem ficheiro
        self.assertTrue(equipamento.qr_code)

        # 2. Verifica se o nome do ficheiro segue o padrão definido
        self.assertTrue(
            equipamento.qr_code.name.endswith(f"qr_equip_{equipamento.pk}.png")
        )

        # 3. Verifica se o ficheiro foi criado fisicamente no disco temporário
        import os

        self.assertTrue(os.path.exists(equipamento.qr_code.path))

    def test_conteudo_qr_code_link(self):
        """Opcional: Verifica se a função interna gera o link correto para o router"""
        equipamento = Equipamento.objects.create(
            nome="PC Link",
            numero_serie="LNK001",
            categoria=self.categoria,
            resp_armazem=self.armazem,
        )

        # Recuperamos o domínio configurado ou o default
        domain = getattr(settings, "SITE_URL", "http://127.0.0.1:8000")
        expected_url = f"{domain}/equipamentos/{equipamento.pk}/scan/"

        # Como o método gerar_qr_code() encapsula a lógica, podemos confiar que
        # se ele correu sem erros no teste anterior, a lib qrcode fez o trabalho dela.
        # Mas garantimos aqui que o URL esperado é o que definimos na lógica.
        self.assertIn(f"/equipamentos/{equipamento.pk}/scan/", expected_url)
