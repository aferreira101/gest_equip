from django.test import TestCase
from django.contrib.auth import get_user_model
from django.utils import timezone
from gestao.forms import EquipamentoForm, MovimentoForm
from gestao.models import Equipamento, Categoria, Armazem, Movimento

User = get_user_model()


class EquipamentoFormTest(TestCase):
    def setUp(self):

        self.categoria = Categoria.objects.create(nome="Informática")
        self.armazem = Armazem.objects.create(nome="Armazém Central")
        self.user = User.objects.create_user(username="testuser", password="pw")

    def test_form_valid_dados_basicos(self):
        """O formulário deve ser válido com os dados obrigatórios mínimos."""
        form_data = {
            "nome": "Monitor Dell",
            "numero_serie": "SN-DELL-001",
            "categoria": self.categoria.id,
            "estado_equipamento": "disponivel",
            "data_aquisicao": timezone.now().date(),
            "resp_armazem": self.armazem.id,
        }

        form = EquipamentoForm(data=form_data)
        self.assertTrue(form.is_valid(), form.errors)

    def test_form_invalid_sem_dados(self):
        """O formulário deve falhar se não tiver dados obrigatórios (ex: nome, serial)."""
        form = EquipamentoForm(data={})

        self.assertFalse(form.is_valid())
        self.assertIn("nome", form.errors)
        self.assertIn("numero_serie", form.errors)
        self.assertIn("categoria", form.errors)

    def test_init_campos_opcionais(self):
        """Verifica se resp_armazem e resp_utilizador foram definidos como não obrigatórios no __init__."""
        form = EquipamentoForm()

        self.assertFalse(form.fields["resp_armazem"].required)
        self.assertFalse(form.fields["resp_utilizador"].required)

    def test_init_modo_criacao_campos_ativos(self):
        """No modo de CRIAÇÃO (sem instance), os campos de responsável devem estar habilitados."""
        form = EquipamentoForm()

        self.assertFalse(form.fields["resp_armazem"].disabled)
        self.assertFalse(form.fields["resp_utilizador"].disabled)

    def test_init_modo_edicao_campos_desativados(self):
        """No modo de EDIÇÃO (com instance), os campos de responsável devem estar desativados (disabled)."""

        equipamento = Equipamento.objects.create(
            nome="PC Antigo",
            numero_serie="SN-OLD",
            categoria=self.categoria,
            resp_armazem=self.armazem,
        )

        form = EquipamentoForm(instance=equipamento)

        self.assertTrue(form.fields["resp_armazem"].disabled)
        self.assertTrue(form.fields["resp_utilizador"].disabled)

    def test_widgets_e_atributos_css(self):
        """Verifica se as classes CSS e placeholders foram aplicados corretamente."""
        form = EquipamentoForm()

        self.assertEqual(form.fields["nome"].widget.attrs["class"], "form-control")
        self.assertEqual(form.fields["categoria"].widget.attrs["class"], "form-control")

        self.assertEqual(
            form.fields["nome"].widget.attrs["placeholder"], "ex. Monitor HP"
        )
        self.assertEqual(
            form.fields["descricao"].widget.attrs["placeholder"],
            "Descrição detalhada do equipamento...",
        )

    def test_labels_customizadas(self):
        """Verifica se as labels foram alteradas no __init__."""
        form = EquipamentoForm()

        self.assertEqual(form.fields["nome"].label, "Nome do Equipamento")
        self.assertEqual(form.fields["resp_armazem"].label, "Armazém Responsável")
        self.assertEqual(form.fields["data_aquisicao"].label, "Data de Aquisição")

    def test_help_text(self):
        """Verifica se o help_text foi aplicado."""
        form = EquipamentoForm()
        self.assertEqual(
            form.fields["numero_serie"].help_text,
            "Número único de identificação do equipamento",
        )


class MovimentoFormTest(TestCase):
    def setUp(self):
        self.categoria = Categoria.objects.create(nome="TI")
        self.armazem = Armazem.objects.create(nome="Armazém A")
        self.user = User.objects.create_user(username="user1", password="pw")

        # Equipamento Disponível (Cenário Ideal)
        self.eq_disponivel = Equipamento.objects.create(
            nome="PC Bom",
            numero_serie="SN-OK",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            estado_equipamento=Equipamento.EstadoEquipamento.DISPONIVEL,
        )

        # Equipamento em Manutenção
        self.eq_manutencao = Equipamento.objects.create(
            nome="PC Quebrado",
            numero_serie="SN-BAD",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            estado_equipamento=Equipamento.EstadoEquipamento.MANUTENCAO,
        )

        # Equipamento Obsoleto
        self.eq_obsoleto = Equipamento.objects.create(
            nome="PC Velho",
            numero_serie="SN-OLD",
            categoria=self.categoria,
            resp_armazem=self.armazem,
            estado_equipamento=Equipamento.EstadoEquipamento.OBSOLETO,
        )

    def test_init_equipamento_predefinido(self):
        """Testa se o campo equipamento fica hidden e preenchido quando passado no init."""
        form = MovimentoForm(equipamento_predefinido=self.eq_disponivel)

        self.assertTrue(form.fields["equipamento"].widget.is_hidden)
        self.assertEqual(form.fields["equipamento"].initial, self.eq_disponivel)
        # Verifica se o help_text do equipamento desaparece
        self.assertFalse(form.fields["equipamento"].help_text)

    def test_clean_sucesso_com_predefinido(self):
        """Testa envio válido usando equipamento predefinido (sem passar 'equipamento' no data)."""
        form_data = {"destino_utilizador": self.user.id}
        # Passamos o objeto no init, e o form deve injetá-lo no cleaned_data
        form = MovimentoForm(data=form_data, equipamento_predefinido=self.eq_disponivel)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["equipamento"], self.eq_disponivel)

    def test_clean_erro_sem_destino(self):
        """Erro se não selecionar nem armazém nem utilizador."""
        form_data = {"equipamento": self.eq_disponivel.id}
        form = MovimentoForm(data=form_data)

        self.assertFalse(form.is_valid())
        self.assertIn("Selecione um destino.", form.errors["__all__"])

    def test_clean_erro_dois_destinos(self):
        """Erro se selecionar ambos os destinos."""
        form_data = {
            "equipamento": self.eq_disponivel.id,
            "destino_armazem": self.armazem.id,
            "destino_utilizador": self.user.id,
        }
        form = MovimentoForm(data=form_data)

        self.assertFalse(form.is_valid())
        self.assertIn("Só pode ter um destino.", form.errors["__all__"])

    def test_clean_erro_equipamento_manutencao(self):
        """Bloqueio de movimento para equipamento em manutenção."""
        form_data = {
            "destino_utilizador": self.user.id,
        }
        form = MovimentoForm(data=form_data, equipamento_predefinido=self.eq_manutencao)

        self.assertFalse(form.is_valid())
        self.assertTrue(any("manutenção" in e for e in form.errors.get("__all__", [])))

    def test_clean_erro_equipamento_obsoleto(self):
        """Bloqueio de movimento para equipamento obsoleto."""
        form_data = {
            "destino_utilizador": self.user.id,
        }
        form = MovimentoForm(data=form_data, equipamento_predefinido=self.eq_obsoleto)

        self.assertFalse(form.is_valid())
        self.assertTrue(any("obsoleto" in e for e in form.errors.get("__all__", [])))

    def test_clean_erro_movimento_pendente_existente(self):
        """Bloqueio se já houver um movimento pendente para o equipamento."""
        # Criar um movimento pendente prévio
        Movimento.objects.create(
            equipamento=self.eq_disponivel,
            destino_utilizador=self.user,
            estado_movimento=Movimento.EstadoMovimento.PENDENTE,
        )

        form_data = {
            "equipamento": self.eq_disponivel.id,
            "destino_armazem": self.armazem.id,
        }
        form = MovimentoForm(data=form_data)

        self.assertFalse(form.is_valid())
        self.assertTrue(
            any("movimento pendente" in e for e in form.errors.get("__all__", []))
        )

    def test_queryset_filtro_status(self):
        """O dropdown de equipamentos só deve mostrar DISPONIVEL ou EM_USO."""
        form = MovimentoForm()
        queryset = form.fields["equipamento"].queryset

        self.assertIn(self.eq_disponivel, queryset)
        self.assertNotIn(self.eq_manutencao, queryset)
        self.assertNotIn(self.eq_obsoleto, queryset)
