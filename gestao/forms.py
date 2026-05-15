from django import forms
from .models import Equipamento, Movimento


class EquipamentoForm(forms.ModelForm):
    class Meta:
        model = Equipamento
        fields = [
            "nome",
            "numero_serie",
            "categoria",
            "estado_equipamento",
            "resp_armazem",
            "resp_utilizador",
            "data_aquisicao",
            "descricao",
        ]
        widgets = {
            "nome": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "ex. Monitor HP"}
            ),
            "numero_serie": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "ex. MHP01"}
            ),
            "categoria": forms.Select(attrs={"class": "form-control"}),
            "estado_equipamento": forms.Select(attrs={"class": "form-control"}),
            "resp_armazem": forms.Select(attrs={"class": "form-control"}),
            "resp_utilizador": forms.Select(attrs={"class": "form-control"}),
            "data_aquisicao": forms.DateInput(
                attrs={"class": "form-control", "type": "date"}
            ),
            "descricao": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "placeholder": "Descrição detalhada do equipamento...",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Responsável opcionais
        self.fields["resp_armazem"].required = False
        self.fields["resp_utilizador"].required = False

        # Desativar campos para edição
        if self.instance and self.instance.pk:
            self.fields["resp_armazem"].disabled = True
            self.fields["resp_utilizador"].disabled = True

        # Labels
        self.fields["nome"].label = "Nome do Equipamento"
        self.fields["resp_armazem"].label = "Armazém Responsável"
        self.fields["resp_utilizador"].label = "Utilizador Responsável"
        self.fields["data_aquisicao"].label = "Data de Aquisição"

        # Help texts
        self.fields["numero_serie"].help_text = (
            "Número único de identificação do equipamento"
        )

    def clean(self):
        cleaned_data = super().clean()
        return cleaned_data


class MovimentoForm(forms.ModelForm):
    equipamento = forms.ModelChoiceField(
        queryset=Equipamento.objects.filter(
            estado_equipamento__in=[
                Equipamento.EstadoEquipamento.DISPONIVEL,
                Equipamento.EstadoEquipamento.EM_USO,
            ]
        ),
        required=True,
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    class Meta:
        model = Movimento
        fields = ["equipamento", "destino_armazem", "destino_utilizador"]
        widgets = {
            "destino_armazem": forms.Select(attrs={"class": "form-control"}),
            "destino_utilizador": forms.Select(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        self.equipamento_predefinido = kwargs.pop("equipamento_predefinido", None)
        super().__init__(*args, **kwargs)

        # Se temos um equipamento predefinido, escondemos o campo equipamento
        if self.equipamento_predefinido:
            self.fields["equipamento"].widget = forms.HiddenInput()
            self.fields["equipamento"].initial = self.equipamento_predefinido
            self.fields["equipamento"].required = False

        # Labels
        self.fields["equipamento"].label = "Equipamento"
        self.fields["destino_armazem"].label = "Armazém Destino"
        self.fields["destino_utilizador"].label = "Utilizador Destino"

        # Campos opcionais
        self.fields["destino_armazem"].required = False
        self.fields["destino_utilizador"].required = False

        # Help texts
        if not self.equipamento_predefinido:
            self.fields["equipamento"].help_text = (
                "Selecione o equipamento a movimentar"
            )
        self.fields["destino_armazem"].help_text = (
            "Selecione um armazém como destino (opcional)"
        )
        self.fields["destino_utilizador"].help_text = (
            "Selecione um utilizador como destino (opcional)"
        )

    def clean(self):
        cleaned_data = super().clean()

        if self.equipamento_predefinido and not cleaned_data.get("equipamento"):
            cleaned_data["equipamento"] = self.equipamento_predefinido

        # Verificar se tem destino
        destino_armazem = cleaned_data.get("destino_armazem")
        destino_utilizador = cleaned_data.get("destino_utilizador")

        if not destino_armazem and not destino_utilizador:
            raise forms.ValidationError("Selecione um destino.")

        if destino_armazem and destino_utilizador:
            # Texto ajustado para bater certo com os testes e models.py
            raise forms.ValidationError("Só pode ter um destino.")

        # Garantir que equipamento existe antes de validar estado
        equipamento = cleaned_data.get("equipamento") or self.equipamento_predefinido
        movimento_pendente_existe = False

        if equipamento:
            if (
                equipamento.estado_equipamento
                == Equipamento.EstadoEquipamento.MANUTENCAO
            ):
                raise forms.ValidationError(
                    "Equipamento em manutenção não pode ser movimentado"
                )
            elif (
                equipamento.estado_equipamento == Equipamento.EstadoEquipamento.OBSOLETO
            ):
                raise forms.ValidationError(
                    "Equipamento obsoleto não pode ser movimentado"
                )

            # Garantir que equipamento não tem outro movimento pendente
            movimento_pendente_existe = Movimento.objects.filter(
                equipamento=equipamento,
                estado_movimento=Movimento.EstadoMovimento.PENDENTE,
            ).exists()

        if movimento_pendente_existe:
            raise forms.ValidationError(
                "Já existe um movimento pendente para este equipamento. Aguarde resolução."
            )

        return cleaned_data
