import qrcode
from io import BytesIO
from PIL import Image, ImageDraw
from django.core.files import File
from django.db import models, transaction
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.utils import timezone
from django.urls import reverse
from django.db.models import Q, Prefetch
from django.conf import settings


User = get_user_model()


# QuerySet para Equipamentos
class EquipamentoQuerySet(models.QuerySet):
    def com_historico_movimentos(self):
        """Pré-carrega movimentos recentes"""
        movimentos_prefetch = Prefetch(
            "movimento_set",
            queryset=Movimento.objects.select_related(
                "origem_armazem",
                "origem_utilizador",
                "destino_armazem",
                "destino_utilizador",
            ).order_by("-data_criacao"),
        )
        return self.prefetch_related(movimentos_prefetch)

    def com_responsaveis(self):
        """Pré-carrega FKs dos responsáveis"""
        return self.select_related("categoria", "resp_armazem", "resp_utilizador")

    def search(self, query):
        """Lógica de pesquisa textual"""
        if not query:
            return self
        return self.filter(
            Q(nome__icontains=query)
            | Q(numero_serie__icontains=query)
            | Q(descricao__icontains=query)
        )

    def filtrar_por_responsavel_str(self, responsavel_str):
        """Recebe a string 'user_1' ou 'armazem_2' e filtra"""
        if not responsavel_str:
            return self

        if responsavel_str.startswith("user_"):
            user_id = responsavel_str.replace("user_", "")
            return self.filter(resp_utilizador_id=user_id)

        elif responsavel_str.startswith("armazem_"):
            armazem_id = responsavel_str.replace("armazem_", "")
            return self.filter(resp_armazem_id=armazem_id)

        return self


# QuerySet para Movimentos
class MovimentoQuerySet(models.QuerySet):
    def com_detalhes_completos(self):
        return self.select_related(
            "equipamento",
            "equipamento__categoria",
            "equipamento__resp_armazem",
            "equipamento__resp_utilizador",
            "origem_armazem",
            "origem_utilizador",
            "destino_armazem",
            "destino_utilizador",
        )

    def pendentes(self):
        return self.filter(estado_movimento=Movimento.EstadoMovimento.PENDENTE)

    def para_utilizador(self, user):
        return self.filter(destino_utilizador=user)

    def verificar_pendentes(self, equipamento):
        """Verifica se já existe um movimento pendente para o equipamento"""
        return self.filter(
            equipamento=equipamento, estado_movimento=Movimento.EstadoMovimento.PENDENTE
        ).exists()

    @transaction.atomic
    def criar_com_regras_negocio(self, form, user):
        """Verifica se tem permissão - Salva o movimento - Auto-aprova se for staff a enviar para o Armazém"""
        movimento = form.save(commit=False)
        equipamento = movimento.equipamento

        # Valida responsável
        if not user.is_staff:
            if equipamento.resp_utilizador != user:
                raise ValidationError(
                    "Não tem permissão para movimentar este equipamento. "
                    "Apenas pode movimentar equipamentos sob sua responsabilidade."
                )

        # Valida estado
        if not equipamento.pode_ser_movimentado:
            raise ValidationError("Este equipamento não pode ser movimentado.")

        # Valida Pendente
        if self.verificar_pendentes(equipamento):
            raise ValidationError(
                "Já existe um movimento pendente para este equipamento."
            )

        movimento.save()

        # Aprovação automática se Staff movimenta para Armazém
        msg_sucesso = "Movimento criado com sucesso!"

        if movimento.destino_armazem and user.is_staff:
            movimento.aprovar(aprovador=user)
            msg_sucesso = "Movimento para armazém aprovado automaticamente (Staff)."

        return movimento, msg_sucesso


# Categoria
class Categoria(models.Model):
    nome = models.CharField(max_length=100, unique=True)
    descricao = models.TextField("Descrição", blank=True)

    class Meta:
        verbose_name = "Categoria"
        verbose_name_plural = "Categorias"
        ordering = ["nome"]

    def __str__(self):
        return self.nome


# Armazém
class Armazem(models.Model):
    nome = models.CharField("Armazém", max_length=100, unique=True)

    class Meta:
        verbose_name = "Armazém"
        verbose_name_plural = "Armazéns"
        ordering = ["nome"]

    def __str__(self):
        return self.nome


# Equipamento
class Equipamento(models.Model):
    class EstadoEquipamento(models.TextChoices):
        DISPONIVEL = "disponivel", "Disponível"
        EM_USO = "em_uso", "Em uso"
        MANUTENCAO = "manutencao", "Em manutenção"
        OBSOLETO = "obsoleto", "Obsoleto"

    nome = models.CharField("Nome", max_length=100)
    numero_serie = models.CharField(
        "Número de série", max_length=100, unique=True, db_index=True
    )
    qr_code = models.ImageField(upload_to="qrcodes/", blank=True)
    categoria = models.ForeignKey(
        Categoria, on_delete=models.SET_NULL, null=True, verbose_name="Categoria"
    )

    estado_equipamento = models.CharField(
        "Estado do equipamento",
        max_length=20,
        choices=EstadoEquipamento.choices,
        default=EstadoEquipamento.DISPONIVEL,
        blank=True,
        db_index=True,
    )

    resp_armazem = models.ForeignKey(
        Armazem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Responsável Armazém",
        db_index=True,
    )
    resp_utilizador = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name="Responsável Utilizador",
        db_index=True,
    )

    data_aquisicao = models.DateTimeField("Data de aquisição", blank=True, null=True)
    data_criacao = models.DateTimeField("Data de criação", auto_now_add=True)
    descricao = models.TextField("Descrição", blank=True)

    recebido = models.BooleanField(default=False)

    # QuerySet Manager
    objects = EquipamentoQuerySet.as_manager()

    class Meta:
        verbose_name = "Equipamento"
        verbose_name_plural = "Equipamentos"
        ordering = ["nome", "numero_serie"]
        indexes = [
            models.Index(fields=["estado_equipamento", "resp_armazem"]),
            models.Index(fields=["estado_equipamento", "resp_utilizador"]),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if self.data_aquisicao:
            check_date = self.data_aquisicao
            if hasattr(check_date, "date"):
                check_date = check_date.date()

            if check_date > timezone.now().date():
                errors["data_aquisicao"] = "Data de aquisição não pode ser futura."

        if self.resp_utilizador:

            if self.resp_armazem:
                errors["resp_utilizador"] = (
                    "O equipamento só pode ter um responsável: armazém OU utilizador."
                )

            if self.estado_equipamento != self.EstadoEquipamento.EM_USO:
                self.estado_equipamento = self.EstadoEquipamento.EM_USO

        else:

            if not self.resp_armazem:

                primeiro_armazem = Armazem.objects.order_by("id").first()

                if primeiro_armazem:

                    self.resp_armazem = primeiro_armazem
                else:

                    raise ValidationError(
                        "Não foi selecionado nenhum responsável e não existem armazéns criados no sistema para atribuição automática."
                    )

            if self.estado_equipamento == self.EstadoEquipamento.EM_USO:
                self.estado_equipamento = self.EstadoEquipamento.DISPONIVEL

        if errors:
            raise ValidationError(errors)

    def gerar_qr_code(self):
        """Gera a imagem do QR Code e retorna o ficheiro em memória"""
        # Define aqui o domínio do teu site.
        # Em produção, deves ter isto no settings.py, ex: settings.SITE_URL
        domain = getattr(settings, "SITE_URL", "http://127.0.0.1:8000")

        # O URL que vai ser lido. Ex: http://site.com/equipamentos/15/validar/
        qr_content = f"{domain}/equipamentos/{self.pk}/scan/"

        # Configuração da Imagem
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_H,  # Alta correção de erro (bom para impressão)
            box_size=10,
            border=4,
        )
        qr.add_data(qr_content)
        qr.make(fit=True)

        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")

        # Guardar num buffer de memória
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        return buffer

    def save(self, *args, **kwargs):
        # 1. Executa validações
        self.full_clean()

        # 2. Verifica se é uma criação (não tem ID)
        is_new = self.pk is None

        # 3. Grava primeiro se for novo (para o DB gerar o ID)
        if is_new:
            super().save(*args, **kwargs)

        # 4. Se não tiver QR Code (ou se acabamos de criar o registo)
        if not self.qr_code:
            try:
                buffer = self.gerar_qr_code()
                filename = f"qr_equip_{self.pk}.png"

                # save=False evita um loop infinito de saves
                self.qr_code.save(filename, File(buffer), save=False)

                # Forçamos a atualização apenas do campo qr_code
                super().save(update_fields=["qr_code"])
            except Exception as e:
                # Opcional: Logar erro se falhar a geração, mas não impedir o save
                print(f"Erro ao gerar QR Code: {e}")

        # 5. Se foi um update normal (não novo), grava as alterações normais
        if not is_new:
            super().save(*args, **kwargs)

    @property
    def responsavel(self):
        return self.resp_armazem or self.resp_utilizador

    @property
    def esta_disponivel(self):
        return self.estado_equipamento == self.EstadoEquipamento.DISPONIVEL

    @property
    def pode_ser_movimentado(self):
        estados_bloqueados = [
            self.EstadoEquipamento.MANUTENCAO,
            self.EstadoEquipamento.OBSOLETO,
        ]
        return self.estado_equipamento not in estados_bloqueados

    def get_absolute_url(self):
        return reverse("gestao:detalhe_equipamento", args=[str(self.id)])

    def __str__(self):
        return f"{self.nome} ({self.numero_serie})"


# Movimento
class Movimento(models.Model):
    class EstadoMovimento(models.TextChoices):
        PENDENTE = "pendente", "Pendente"
        APROVADO = "aprovado", "Aprovado"
        REJEITADO = "rejeitado", "Rejeitado"

    estado_movimento = models.CharField(
        "Estado do movimento",
        max_length=20,
        choices=EstadoMovimento.choices,
        default=EstadoMovimento.PENDENTE,
        db_index=True,
    )

    equipamento = models.ForeignKey(
        Equipamento, on_delete=models.CASCADE, verbose_name="Equipamento"
    )

    # Origem automática definida pelo responsável atual
    origem_armazem = models.ForeignKey(
        Armazem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimentos_origem",
        editable=False,
        verbose_name="Armazém de origem",
    )
    origem_utilizador = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimentos_enviados",
        editable=False,
        verbose_name="Utilizador de origem",
    )

    # Destino escolhido, necessita sempre de validação
    destino_armazem = models.ForeignKey(
        Armazem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimentos_destino",
        verbose_name="Armazém de destino",
        db_index=True,
    )

    destino_utilizador = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="movimentos_recebidos",
        verbose_name="Utilizador de destino",
        db_index=True,
    )

    # Datas
    data_criacao = models.DateTimeField("Data de criação", auto_now_add=True)
    data_movimento = models.DateTimeField("Data do movimento", default=timezone.now)
    data_aprovacao = models.DateTimeField("Data de aprovação", null=True, blank=True)

    # QuerySet Manager
    objects = MovimentoQuerySet.as_manager()

    class Meta:
        verbose_name = "Movimento"
        verbose_name_plural = "Movimentos"
        ordering = ["-data_criacao"]
        indexes = [
            models.Index(fields=["estado_movimento", "data_criacao"]),
            models.Index(fields=["equipamento", "estado_movimento"]),
        ]

    def clean(self):
        super().clean()
        errors = {}

        try:
            equipamento = self.equipamento
        except Equipamento.DoesNotExist:
            return

        # Validação para equipamento em manutenção ou obsoleto
        if not equipamento.pode_ser_movimentado:
            estado = self.equipamento.estado_equipamento
            if estado == Equipamento.EstadoEquipamento.MANUTENCAO:
                errors["equipamento"] = (
                    "Equipamento em manutenção não pode ser movimentado"
                )

            else:
                errors["equipamento"] = "Equipamento obsoleto não pode ser movimentado"

        # Validações para origem e destino válidos
        # Origem
        if not self.pk or (not self.origem_armazem and not self.origem_utilizador):
            if equipamento.resp_armazem:
                self.origem_armazem = self.equipamento.resp_armazem
                self.origem_utilizador = None

            elif equipamento.resp_utilizador:
                self.origem_utilizador = self.equipamento.resp_utilizador
                self.origem_armazem = None

            else:
                errors["equipamento"] = "O equipamento não tem um responsável definido."

        # Destino válido
        if not self.destino_armazem and not self.destino_utilizador:
            errors["destino_armazem"] = "Selecione um destino."
            errors["destino_utilizador"] = "Selecione um destino."

        # Destino único
        if self.destino_armazem and self.destino_utilizador:
            errors["destino_armazem"] = "Só pode ter um destino."
            errors["destino_utilizador"] = "Só pode ter um destino."

        # Origem e Destino diferentes
        if (
            self.origem_armazem == self.destino_armazem
            and self.origem_utilizador == self.destino_utilizador
        ):
            errors["destino_armazem"] = "A origem e o destino não podem ser iguais."
            errors["destino_utilizador"] = "A origem e o destino não podem ser iguais."

        if errors:
            raise ValidationError(errors)

    @transaction.atomic
    def aprovar(self, aprovador=None):
        # Aprova o movimento e atualiza o equipamento
        if self.estado_movimento != self.EstadoMovimento.PENDENTE:
            raise ValidationError("Apenas movimentos pendentes podem ser aprovados.")

        if self.destino_utilizador and aprovador != self.destino_utilizador:
            raise ValidationError(
                "Apenas o utilizador destino pode aprovar o movimento."
            )

        if self.destino_armazem and (not aprovador or not aprovador.is_staff):
            raise ValidationError(
                "Apenas staff pode aprovar movimentos para o armazém."
            )

        # Atualização do equipamento
        if self.destino_utilizador:
            self.equipamento.resp_utilizador = self.destino_utilizador
            self.equipamento.resp_armazem = None
            self.equipamento.estado_equipamento = Equipamento.EstadoEquipamento.EM_USO

        elif self.destino_armazem:
            self.equipamento.resp_armazem = self.destino_armazem
            self.equipamento.resp_utilizador = None
            self.equipamento.estado_equipamento = (
                Equipamento.EstadoEquipamento.DISPONIVEL
            )

        # Atualização do movimento
        self.estado_movimento = self.EstadoMovimento.APROVADO
        self.data_aprovacao = timezone.now()

        self.equipamento.save()
        self.save()

    @transaction.atomic
    def rejeitar(self):
        """Rejeita o movimento"""
        if self.estado_movimento != self.EstadoMovimento.PENDENTE:
            raise ValidationError("Apenas movimentos pendentes podem ser rejeitados.")

        self.estado_movimento = self.EstadoMovimento.REJEITADO
        self.save()

    @transaction.atomic
    def save(self, *args, **kwargs):
        # Novos movimentos são sempre pendentes
        if not self.pk:
            self.estado_movimento = self.EstadoMovimento.PENDENTE

        # Atualização automática da data de aprovação
        if (
            self.estado_movimento == self.EstadoMovimento.APROVADO
            and not self.data_aprovacao
        ):
            self.data_aprovacao = timezone.now()

        super().save(*args, **kwargs)

    @property
    def origem(self):
        # Retorna a origem do movimento
        return self.origem_armazem or self.origem_utilizador

    @property
    def destino(self):
        # Retorna o destino do movimento
        return self.destino_armazem or self.destino_utilizador

    @property
    def pode_ser_aprovado(self):
        # Verifica se o movimento pode ser aprovado/rejeitado
        return self.estado_movimento == self.EstadoMovimento.PENDENTE

    @property
    def necessita_aprovacao_por(self):
        # Quem tem de aprovar o movimento
        if self.destino_utilizador:
            return self.destino_utilizador
        elif self.destino_armazem:
            return "Armazém"

    def get_absolute_url(self):
        return reverse("gestao:detalhe_movimento", args=[str(self.id)])

    def __str__(self):
        return f"{self.equipamento.nome} - {self.origem} -> {self.destino} ({self.get_estado_movimento_display()})"
