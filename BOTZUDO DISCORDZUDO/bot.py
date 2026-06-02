import discord
from discord.ext import commands, tasks
from discord import app_commands
import os
import json
from datetime import datetime, timedelta
from dotenv import load_dotenv
import asyncio

load_dotenv()

# --------------------------------------------------------------------------- #
# Configuração                                                                 #
# --------------------------------------------------------------------------- #

TOKEN           = os.getenv("DISCORD_TOKEN")
LOG_CHANNEL_ID  = 1509016354018299944
ADMIN_ROLE_NAME = "Super Teta"

BASE_DIR        = os.path.dirname(__file__)
PRODUTOS_FILE   = os.path.join(BASE_DIR, "produtos.txt")
PRECOS_FILE     = os.path.join(BASE_DIR, "precos.json")
ENCOMENDAS_FILE = os.path.join(BASE_DIR, "encomendas.json")
CRAFT_FILE      = os.path.join(BASE_DIR, "craft.json")

TIPOS = ["CNPJ", "CPF", "Parceria", "Aliança"]

# --------------------------------------------------------------------------- #
# Utilitários de dados                                                         #
# --------------------------------------------------------------------------- #

def carregar_produtos() -> list:
    if not os.path.exists(PRODUTOS_FILE):
        return []
    with open(PRODUTOS_FILE, "r", encoding="utf-8") as f:
        return [l.strip() for l in f if l.strip()]

def salvar_produtos(produtos: list):
    with open(PRODUTOS_FILE, "w", encoding="utf-8") as f:
        for p in produtos:
            f.write(f"{p}\n")

def carregar_precos() -> dict:
    if not os.path.exists(PRECOS_FILE):
        return {}
    with open(PRECOS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def salvar_precos(precos: dict):
    with open(PRECOS_FILE, "w", encoding="utf-8") as f:
        json.dump(precos, f, ensure_ascii=False, indent=2)

def carregar_encomendas() -> list:
    if not os.path.exists(ENCOMENDAS_FILE):
        return []
    with open(ENCOMENDAS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def salvar_encomendas(encomendas: list):
    with open(ENCOMENDAS_FILE, "w", encoding="utf-8") as f:
        json.dump(encomendas, f, ensure_ascii=False, indent=2)

def carregar_craft() -> dict:
    if not os.path.exists(CRAFT_FILE):
        return {}
    with open(CRAFT_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def salvar_craft(craft: dict):
    with open(CRAFT_FILE, "w", encoding="utf-8") as f:
        json.dump(craft, f, ensure_ascii=False, indent=2)

def formatar_preco(preco: str) -> str:
    preco = preco.strip()
    return preco if preco.startswith("R$") else f"R${preco}"

def catalogo_por_tipo(tipo: str) -> dict:
    produtos = carregar_produtos()
    precos   = carregar_precos()
    return {p: precos.get(p.lower(), {}).get(tipo, "A definir") for p in produtos}

def is_admin(member: discord.Member) -> bool:
    return (
        member.guild_permissions.administrator
        or any(r.name == ADMIN_ROLE_NAME for r in member.roles)
    )

def check_admin():
    """Check de permissão para comandos slash de admin."""
    async def predicate(interaction: discord.Interaction) -> bool:
        if not is_admin(interaction.user):
            await interaction.response.send_message("🚫 Apenas admins podem usar este comando.", ephemeral=True)
            return False
        return True
    return app_commands.check(predicate)

def ts() -> str:
    return datetime.now().strftime("%d/%m/%Y %H:%M")

# --------------------------------------------------------------------------- #
# Setup                                                                        #
# --------------------------------------------------------------------------- #

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)

@bot.event
async def on_ready():
    await bot.tree.sync()
    print(f"✅ Bot conectado como {bot.user}")
    await bot.change_presence(activity=discord.Game(name="/encomenda para fazer pedidos"))
    if not task_pendentes.is_running():
        task_pendentes.start()

async def enviar_log(guild: discord.Guild, embed: discord.Embed):
    if not guild:
        return
    canal = guild.get_channel(LOG_CHANNEL_ID)
    if canal:
        try:
            await canal.send(embed=embed)
        except discord.Forbidden:
            print(f"⚠️ Sem permissão para enviar no canal de log.")

# --------------------------------------------------------------------------- #
# PRODUTOS — slash com autocomplete                                            #
# --------------------------------------------------------------------------- #

async def autocomplete_produto(interaction: discord.Interaction, current: str):
    produtos = carregar_produtos()
    return [
        app_commands.Choice(name=p, value=p)
        for p in produtos if current.lower() in p.lower()
    ][:25]

async def autocomplete_tipo(interaction: discord.Interaction, current: str):
    return [
        app_commands.Choice(name=t, value=t)
        for t in TIPOS if current.lower() in t.lower()
    ]

async def autocomplete_craft(interaction: discord.Interaction, current: str):
    craft = carregar_craft()
    return [
        app_commands.Choice(name=dados["nome"], value=chave)
        for chave, dados in craft.items()
        if current.lower() in dados["nome"].lower()
    ][:25]


@bot.tree.command(name="addproduto", description="[ADMIN] Cadastra um novo produto")
@app_commands.describe(nome="Nome do produto a cadastrar")
@check_admin()
async def addproduto(interaction: discord.Interaction, nome: str):
    if not is_admin(interaction.user):
        await interaction.response.send_message("🚫 Apenas admins podem cadastrar produtos.", ephemeral=True)
        return

    produtos = carregar_produtos()
    if any(p.lower() == nome.lower() for p in produtos):
        await interaction.response.send_message(f"⚠️ O produto **{nome}** já está cadastrado.", ephemeral=True)
        return

    produtos.append(nome)
    salvar_produtos(produtos)

    embed = discord.Embed(title="✅ Produto Cadastrado", color=discord.Color.green())
    embed.add_field(name="Produto",       value=nome.title(), inline=True)
    embed.add_field(name="Próximo passo", value="Use `/setpreco` para definir os preços por tipo.", inline=False)
    embed.set_footer(text=f"Cadastrado por {interaction.user.display_name} • {ts()}")
    await interaction.response.send_message(embed=embed)

    log = discord.Embed(title="📦 Produto Adicionado", color=discord.Color.green())
    log.add_field(name="Produto", value=nome.title())
    log.add_field(name="Por",     value=interaction.user.mention)
    await enviar_log(interaction.guild, log)


@bot.tree.command(name="delproduto", description="[ADMIN] Remove um produto do catálogo")
@app_commands.describe(nome="Nome do produto a remover")
@app_commands.autocomplete(nome=autocomplete_produto)
@check_admin()
async def delproduto(interaction: discord.Interaction, nome: str):
    if not is_admin(interaction.user):
        await interaction.response.send_message("🚫 Apenas admins podem remover produtos.", ephemeral=True)
        return

    produtos   = carregar_produtos()
    encontrado = next((p for p in produtos if p.lower() == nome.lower()), None)
    if not encontrado:
        await interaction.response.send_message(f"❌ Produto **{nome}** não encontrado.", ephemeral=True)
        return

    produtos.remove(encontrado)
    salvar_produtos(produtos)

    precos = carregar_precos()
    if nome.lower() in precos:
        del precos[nome.lower()]
        salvar_precos(precos)

    embed = discord.Embed(title="🗑️ Produto Removido", color=discord.Color.red())
    embed.add_field(name="Produto", value=encontrado.title(), inline=True)
    embed.set_footer(text=f"Removido por {interaction.user.display_name} • {ts()}")
    await interaction.response.send_message(embed=embed)

    log = discord.Embed(title="🗑️ Produto Removido", color=discord.Color.red())
    log.add_field(name="Produto", value=encontrado.title())
    log.add_field(name="Por",     value=interaction.user.mention)
    await enviar_log(interaction.guild, log)


@bot.tree.command(name="produtos", description="Exibe o catálogo completo com preços por tipo")
async def produtos(interaction: discord.Interaction):
    lista = carregar_produtos()
    if not lista:
        await interaction.response.send_message("📋 Nenhum produto cadastrado ainda. Use `/addproduto`.", ephemeral=True)
        return

    precos = carregar_precos()
    embed  = discord.Embed(title="📋 Catálogo de Produtos", color=discord.Color.gold())
    for produto in lista:
        p      = precos.get(produto.lower(), {})
        linhas = "\n".join(f"**{tipo}:** {p.get(tipo, 'A definir')}" for tipo in TIPOS)
        embed.add_field(name=produto.title(), value=linhas, inline=True)
    embed.set_footer(text=f"Consultado por {interaction.user.display_name} • {ts()}")
    await interaction.response.send_message(embed=embed)


# --------------------------------------------------------------------------- #
# PREÇOS — slash com autocomplete                                              #
# --------------------------------------------------------------------------- #

@bot.tree.command(name="setpreco", description="[ADMIN] Define o preço de um produto por tipo")
@app_commands.describe(produto="Nome do produto", tipo="Tipo (CNPJ, CPF, Parceria, Aliança)", preco="Valor do preço (ex: 500)")
@app_commands.autocomplete(produto=autocomplete_produto, tipo=autocomplete_tipo)
@check_admin()
async def setpreco(interaction: discord.Interaction, produto: str, tipo: str, preco: str):
    if not is_admin(interaction.user):
        await interaction.response.send_message("🚫 Apenas admins podem definir preços.", ephemeral=True)
        return

    tipo_valido = next((t for t in TIPOS if t.lower() == tipo.lower()), None)
    if not tipo_valido:
        await interaction.response.send_message(f"⚠️ Tipo inválido. Use: {', '.join(TIPOS)}", ephemeral=True)
        return

    produtos = carregar_produtos()
    if not any(p.lower() == produto.lower() for p in produtos):
        await interaction.response.send_message(f"❌ Produto **{produto}** não cadastrado. Use `/addproduto` primeiro.", ephemeral=True)
        return

    preco_fmt = formatar_preco(preco)
    precos    = carregar_precos()
    precos.setdefault(produto.lower(), {})[tipo_valido] = preco_fmt
    salvar_precos(precos)

    embed = discord.Embed(title="✅ Preço Definido", color=discord.Color.green())
    embed.add_field(name="Produto", value=produto.title(), inline=True)
    embed.add_field(name="Tipo",    value=tipo_valido,     inline=True)
    embed.add_field(name="Preço",   value=preco_fmt,       inline=True)
    embed.set_footer(text=f"Definido por {interaction.user.display_name} • {ts()}")
    await interaction.response.send_message(embed=embed)

    log = discord.Embed(title="💰 Preço Atualizado", color=discord.Color.green())
    log.add_field(name="Produto", value=produto.title(), inline=True)
    log.add_field(name="Tipo",    value=tipo_valido,     inline=True)
    log.add_field(name="Preço",   value=preco_fmt,       inline=True)
    log.add_field(name="Por",     value=interaction.user.mention, inline=False)
    await enviar_log(interaction.guild, log)


@bot.tree.command(name="delpreco", description="[ADMIN] Remove o preço de um produto por tipo")
@app_commands.describe(produto="Nome do produto", tipo="Tipo a remover")
@app_commands.autocomplete(produto=autocomplete_produto, tipo=autocomplete_tipo)
@check_admin()
async def delpreco(interaction: discord.Interaction, produto: str, tipo: str):
    if not is_admin(interaction.user):
        await interaction.response.send_message("🚫 Apenas admins podem remover preços.", ephemeral=True)
        return

    tipo_valido = next((t for t in TIPOS if t.lower() == tipo.lower()), None)
    if not tipo_valido:
        await interaction.response.send_message(f"⚠️ Tipo inválido. Use: {', '.join(TIPOS)}", ephemeral=True)
        return

    precos = carregar_precos()
    if tipo_valido not in precos.get(produto.lower(), {}):
        await interaction.response.send_message(f"❌ Nenhum preço definido para **{produto}** no tipo **{tipo_valido}**.", ephemeral=True)
        return

    del precos[produto.lower()][tipo_valido]
    salvar_precos(precos)

    embed = discord.Embed(title="🗑️ Preço Removido", color=discord.Color.red())
    embed.add_field(name="Produto", value=produto.title(), inline=True)
    embed.add_field(name="Tipo",    value=tipo_valido,     inline=True)
    embed.set_footer(text=f"Removido por {interaction.user.display_name} • {ts()}")
    await interaction.response.send_message(embed=embed)

    log = discord.Embed(title="🗑️ Preço Removido", color=discord.Color.red())
    log.add_field(name="Produto", value=produto.title(), inline=True)
    log.add_field(name="Tipo",    value=tipo_valido,     inline=True)
    log.add_field(name="Por",     value=interaction.user.mention, inline=False)
    await enviar_log(interaction.guild, log)


# --------------------------------------------------------------------------- #
# ENCOMENDAS — tudo slash                                                      #
# --------------------------------------------------------------------------- #

class ConfirmarEncomendaView(discord.ui.View):
    def __init__(self, encomenda_id: int, autor_id: int):
        super().__init__(timeout=None)
        self.encomenda_id = encomenda_id
        self.autor_id     = autor_id

    async def _atualizar(self, interaction: discord.Interaction, novo_status: str) -> dict | None:
        encomendas = carregar_encomendas()
        for e in encomendas:
            if e["id"] == self.encomenda_id:
                if e["status"] != "pendente":
                    await interaction.response.send_message("⚠️ Esta encomenda já foi processada.", ephemeral=True)
                    return None
                e["status"]            = novo_status
                e[f"{novo_status}_por"] = interaction.user.display_name
                e[f"{novo_status}_em"]  = ts()
                salvar_encomendas(encomendas)
                return e
        await interaction.response.send_message("❌ Encomenda não encontrada.", ephemeral=True)
        return None

    @discord.ui.button(label="✅ Confirmar Encomenda", style=discord.ButtonStyle.success)
    async def confirmar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_admin(interaction.user) and interaction.user.id != self.autor_id:
            await interaction.response.send_message("🚫 Você não pode confirmar esta encomenda.", ephemeral=True)
            return

        dados = await self._atualizar(interaction, "confirmada")
        if not dados:
            return

        itens_texto = "\n".join(f"• {item} — {preco}" for item, preco in dados.get("valores", {}).items())
        embed = discord.Embed(title=f"✅ Encomenda #{self.encomenda_id} Confirmada!", color=discord.Color.green())
        embed.add_field(name="Nome",            value=dados["nome"],            inline=True)
        embed.add_field(name="Facção",          value=dados["faccao"],          inline=True)
        embed.add_field(name="Tipo",            value=dados.get("tipo", "N/A"), inline=True)
        embed.add_field(name="Data de Entrega", value=dados["data"],            inline=True)
        embed.add_field(name="Telefone",        value=dados["telefone"],        inline=True)
        embed.add_field(name="Produtos",        value=itens_texto or "N/A",          inline=False)
        if dados.get("quantidade"):
            embed.add_field(name="Quantidade",  value=str(dados["quantidade"]),      inline=True)
        if dados.get("valor_total"):
            embed.add_field(name="Valor Total", value=f"**{dados['valor_total']}**", inline=True)
        if dados.get("obs"):
            embed.add_field(name="Observações", value=dados["obs"],                  inline=False)
        embed.set_footer(text=f"Confirmada por {interaction.user.display_name} • {ts()}")
        await interaction.response.edit_message(embed=embed, view=None)

        log = discord.Embed(title=f"✅ Encomenda #{self.encomenda_id} Confirmada", color=discord.Color.green())
        log.add_field(name="Confirmada por", value=interaction.user.mention)
        log.add_field(name="Jogador", value=f"{dados['nome']} ({dados['faccao']})", inline=False)
        await enviar_log(interaction.guild, log)

    @discord.ui.button(label="❌ Cancelar Encomenda", style=discord.ButtonStyle.danger)
    async def cancelar(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not is_admin(interaction.user) and interaction.user.id != self.autor_id:
            await interaction.response.send_message("🚫 Você não pode cancelar esta encomenda.", ephemeral=True)
            return

        dados = await self._atualizar(interaction, "cancelada")
        if not dados:
            return

        embed = discord.Embed(title=f"❌ Encomenda #{self.encomenda_id} Cancelada", color=discord.Color.red())
        embed.add_field(name="Nome",   value=dados["nome"],   inline=True)
        embed.add_field(name="Facção", value=dados["faccao"], inline=True)
        embed.set_footer(text=f"Cancelada por {interaction.user.display_name} • {ts()}")
        await interaction.response.edit_message(embed=embed, view=None)

        log = discord.Embed(title=f"❌ Encomenda #{self.encomenda_id} Cancelada", color=discord.Color.red())
        log.add_field(name="Cancelada por", value=interaction.user.mention)
        log.add_field(name="Jogador", value=f"{dados['nome']} ({dados['faccao']})", inline=False)
        await enviar_log(interaction.guild, log)


@bot.tree.command(name="encomenda", description="Faça uma nova encomenda")
@app_commands.describe(
    nome="Seu nome no jogo",
    faccao="Nome da sua facção",
    data="Data de entrega desejada (ex: 25/12)",
    telefone="Telefone de contato no jogo",
    tipo="Tipo da encomenda (CNPJ, CPF, Parceria, Aliança)",
    produto="Produto desejado",
    quantidade="Quantidade do produto",
    obs="Observações adicionais (opcional)"
)
@app_commands.autocomplete(tipo=autocomplete_tipo, produto=autocomplete_produto)
async def encomenda(
    interaction: discord.Interaction,
    nome: str,
    faccao: str,
    data: str,
    telefone: str,
    tipo: str,
    produto: str,
    quantidade: int,
    obs: str = ""
):
    tipo_valido = next((t for t in TIPOS if t.lower() == tipo.lower()), None)
    if not tipo_valido:
        await interaction.response.send_message(f"⚠️ Tipo inválido. Use: {', '.join(TIPOS)}", ephemeral=True)
        return

    produtos = carregar_produtos()
    encontrado = next((p for p in produtos if p.lower() == produto.lower()), None)
    if not encontrado:
        await interaction.response.send_message(f"❌ Produto **{produto}** não encontrado no catálogo.", ephemeral=True)
        return

    precos     = carregar_precos()
    preco_prod = precos.get(encontrado.lower(), {}).get(tipo_valido, "A definir")

    encomendas = carregar_encomendas()

    try:
        valor_unit = float(preco_prod.replace("R$", "").replace(".", "").replace(",", ".").strip())
        valor_total = f"R${valor_unit * quantidade:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    except (ValueError, AttributeError):
        valor_total = "A definir"

    nova = {
        "id":        len(encomendas) + 1,
        "autor_id":  interaction.user.id,
        "autor":     interaction.user.display_name,
        "nome":      nome,
        "faccao":    faccao,
        "data":      data,
        "telefone":  telefone,
        "tipo":      tipo_valido,
        "itens":     [encontrado.title()],
        "valores":   {encontrado.title(): preco_prod},
        "quantidade": quantidade,
        "valor_total": valor_total,
        "obs":       obs,
        "status":    "pendente",
        "criada_em": ts(),
    }
    encomendas.append(nova)
    salvar_encomendas(encomendas)

    embed = discord.Embed(
        title=f"📦 Encomenda #{nova['id']} — Aguardando Confirmação",
        color=discord.Color.yellow()
    )
    embed.add_field(name="Nome",            value=nome,        inline=True)
    embed.add_field(name="Facção",          value=faccao,      inline=True)
    embed.add_field(name="Tipo",            value=tipo_valido, inline=True)
    embed.add_field(name="Data de Entrega", value=data,        inline=True)
    embed.add_field(name="Telefone",        value=telefone,    inline=True)
    embed.add_field(name="Produto",         value=f"{encontrado.title()} — {preco_prod}", inline=False)
    embed.add_field(name="Quantidade",      value=str(quantidade),                        inline=True)
    embed.add_field(name="Valor Total",     value=f"**{valor_total}**",                   inline=True)
    if obs:
        embed.add_field(name="Observações", value=obs, inline=False)
    embed.set_footer(text=f"Feita por {interaction.user.display_name} • {nova['criada_em']}")

    view = ConfirmarEncomendaView(nova["id"], interaction.user.id)
    await interaction.response.send_message(embed=embed, view=view)

    log = discord.Embed(title=f"📦 Nova Encomenda #{nova['id']}", color=discord.Color.blurple())
    log.add_field(name="Jogador",  value=f"{nome} ({faccao})",   inline=True)
    log.add_field(name="Tipo",     value=tipo_valido,             inline=True)
    log.add_field(name="Telefone", value=telefone,                inline=True)
    log.add_field(name="Produto",    value=f"{encontrado.title()} — {preco_prod}", inline=False)
    log.add_field(name="Quantidade", value=str(quantidade),                        inline=True)
    await enviar_log(interaction.guild, log)


@bot.tree.command(name="encomendas", description="Lista suas encomendas (admins veem todas)")
async def encomendas(interaction: discord.Interaction):
    lista  = carregar_encomendas()
    admin  = is_admin(interaction.user)
    visiv  = lista if admin else [e for e in lista if e["autor_id"] == interaction.user.id]

    if not visiv:
        await interaction.response.send_message("📭 Nenhuma encomenda encontrada.", ephemeral=True)
        return

    cores = {"pendente": discord.Color.yellow(), "confirmada": discord.Color.green(), "cancelada": discord.Color.red()}
    await interaction.response.defer(ephemeral=True)
    for e in visiv[-10:]:
        itens_texto = "\n".join(f"• {item} — {preco}" for item, preco in e.get("valores", {}).items())
        embed = discord.Embed(
            title=f"Encomenda #{e['id']} — {e['status'].upper()}",
            color=cores.get(e["status"], discord.Color.default())
        )
        embed.add_field(name="Nome",            value=e["nome"],             inline=True)
        embed.add_field(name="Facção",          value=e["faccao"],           inline=True)
        embed.add_field(name="Tipo",            value=e.get("tipo", "N/A"),  inline=True)
        embed.add_field(name="Data de Entrega", value=e["data"],             inline=True)
        embed.add_field(name="Telefone",        value=e["telefone"],         inline=True)
        embed.add_field(name="Produtos",        value=itens_texto or "N/A",  inline=False)
        if e.get("obs"):
            embed.add_field(name="Observações", value=e["obs"], inline=False)
        embed.set_footer(text=f"Feita em {e['criada_em']} por {e['autor']}")
        await interaction.followup.send(embed=embed, ephemeral=True)


# --------------------------------------------------------------------------- #
# CRAFT — slash com autocomplete                                               #
# --------------------------------------------------------------------------- #

@bot.tree.command(name="addcraft", description="[ADMIN] Cadastra a receita de um produto")
@app_commands.describe(
    produto="Nome do produto",
    ingredientes="Ingredientes e quantidades. Ex: peca_arma 1 cobre 2 corpo_pt 1"
)
@check_admin()
async def addcraft(interaction: discord.Interaction, produto: str, ingredientes: str):
    if not is_admin(interaction.user):
        await interaction.response.send_message("🚫 Apenas admins podem cadastrar receitas.", ephemeral=True)
        return

    partes = ingredientes.split()
    if len(partes) % 2 != 0:
        await interaction.response.send_message(
            "⚠️ Formato inválido. Passe os ingredientes assim: `peca_arma 1 cobre 2`\nUse `_` no lugar de espaços.",
            ephemeral=True
        )
        return

    receita = {}
    try:
        for i in range(0, len(partes), 2):
            ing = partes[i].replace("_", " ")
            qtd = int(partes[i + 1])
            if qtd <= 0:
                raise ValueError
            receita[ing] = qtd
    except ValueError:
        await interaction.response.send_message("⚠️ As quantidades devem ser números inteiros positivos.", ephemeral=True)
        return

    craft = carregar_craft()
    craft[produto.lower()] = {"nome": produto, "ingredientes": receita}
    salvar_craft(craft)

    linhas = "\n".join(f"• {ing.title()}: {qtd}" for ing, qtd in receita.items())
    embed  = discord.Embed(title=f"✅ Receita Cadastrada — {produto.title()}", color=discord.Color.green())
    embed.add_field(name="Ingredientes", value=linhas, inline=False)
    embed.set_footer(text=f"Cadastrado por {interaction.user.display_name} • {ts()}")
    await interaction.response.send_message(embed=embed)

    log = discord.Embed(title=f"🔨 Receita Adicionada — {produto.title()}", color=discord.Color.green())
    log.add_field(name="Ingredientes", value=linhas, inline=False)
    log.add_field(name="Por",          value=interaction.user.mention, inline=False)
    await enviar_log(interaction.guild, log)


@bot.tree.command(name="delcraft", description="[ADMIN] Remove a receita de um produto")
@app_commands.describe(produto="Nome do produto")
@app_commands.autocomplete(produto=autocomplete_craft)
@check_admin()
async def delcraft(interaction: discord.Interaction, produto: str):
    if not is_admin(interaction.user):
        await interaction.response.send_message("🚫 Apenas admins podem remover receitas.", ephemeral=True)
        return

    craft = carregar_craft()
    if produto.lower() not in craft:
        await interaction.response.send_message(f"❌ Receita de **{produto}** não encontrada.", ephemeral=True)
        return

    nome = craft[produto.lower()]["nome"]
    del craft[produto.lower()]
    salvar_craft(craft)

    embed = discord.Embed(title=f"🗑️ Receita Removida — {nome.title()}", color=discord.Color.red())
    embed.set_footer(text=f"Removida por {interaction.user.display_name} • {ts()}")
    await interaction.response.send_message(embed=embed)

    log = discord.Embed(title=f"🗑️ Receita Removida — {nome.title()}", color=discord.Color.red())
    log.add_field(name="Por", value=interaction.user.mention)
    await enviar_log(interaction.guild, log)


@bot.tree.command(name="receitas", description="Lista todas as receitas de craft cadastradas")
async def receitas(interaction: discord.Interaction):
    craft = carregar_craft()
    if not craft:
        await interaction.response.send_message("📋 Nenhuma receita cadastrada. Use `/addcraft`.", ephemeral=True)
        return

    embed = discord.Embed(title="🔨 Receitas de Craft", color=discord.Color.gold())
    for dados in craft.values():
        linhas = "\n".join(f"• {ing.title()}: {qtd}" for ing, qtd in dados["ingredientes"].items())
        embed.add_field(name=dados["nome"].title(), value=linhas, inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="craft", description="Calcule os materiais e custo de craft de um produto")
@app_commands.describe(produto="Produto que deseja craftar", quantidade="Quantidade de unidades")
@app_commands.autocomplete(produto=autocomplete_craft)
async def craft(interaction: discord.Interaction, produto: str, quantidade: int):
    if quantidade <= 0:
        await interaction.response.send_message("⚠️ A quantidade deve ser maior que zero.", ephemeral=True)
        return

    craft_data = carregar_craft()
    if produto.lower() not in craft_data:
        await interaction.response.send_message(f"❌ Receita de **{produto}** não encontrada.", ephemeral=True)
        return

    dados_craft  = craft_data[produto.lower()]
    nome_produto = dados_craft["nome"]
    ingredientes = dados_craft["ingredientes"]

    def formatar_num(n):
        """Formata número com pontos de milhar."""
        return f"{n:,.0f}".replace(",", ".")

    def calcular_intermediarios(craft_data: dict, item_key: str, qtd_necessaria: int) -> dict:
        """Retorna os ingredientes base necessários para produzir qtd_necessaria de item_key,
        expandindo recursivamente os intermediários."""
        if item_key not in craft_data:
            return {item_key: qtd_necessaria}

        dados       = craft_data[item_key]
        qtd_prod    = dados.get("quantidade_produzida", 1)
        runs        = -(-qtd_necessaria // qtd_prod)  # ceil division
        totais      = {}
        for ing, qtd_unit in dados["ingredientes"].items():
            ing_key = ing.lower().replace(" ", "_")
            sub     = calcular_intermediarios(craft_data, ing_key, qtd_unit * runs)
            for k, v in sub.items():
                totais[k] = totais.get(k, 0) + v
        return totais

    craft_data   = carregar_craft()
    qtd_prod     = dados_craft.get("quantidade_produzida", 1)
    runs         = -(-quantidade // qtd_prod)  # quantas rodadas de craft

    # --- Bloco 1: materiais diretos do produto ---
    linhas_direto = []
    intermediarios_necessarios = {}  # {ing_key: qtd_total}
    for ing, qtd_unit in ingredientes.items():
        total     = qtd_unit * runs
        ing_key   = ing.lower().replace(" ", "_")
        linhas_direto.append(f"• {ing.title()}: **{formatar_num(total)}** ({formatar_num(qtd_unit)} × {runs})")
        if ing_key in craft_data:
            intermediarios_necessarios[ing_key] = intermediarios_necessarios.get(ing_key, 0) + total

    # --- Bloco 2: destrinchar intermediários ---
    blocos_inter = []
    totais_base  = {}  # materiais não-craftáveis totais
    # Primeiro adicionar ingredientes diretos que não são craftáveis
    for ing, qtd_unit in ingredientes.items():
        ing_key = ing.lower().replace(" ", "_")
        total   = qtd_unit * runs
        if ing_key not in craft_data:
            totais_base[ing] = totais_base.get(ing, 0) + total

    for ing_key, qtd_total in intermediarios_necessarios.items():
        dados_inter  = craft_data[ing_key]
        qtd_prod_int = dados_inter.get("quantidade_produzida", 1)
        runs_int     = -(-qtd_total // qtd_prod_int)
        linhas_int   = []
        for sub_ing, sub_qtd in dados_inter["ingredientes"].items():
            sub_total = sub_qtd * runs_int
            linhas_int.append(f"• {sub_ing.title()}: **{formatar_num(sub_total)}** ({formatar_num(sub_qtd)} × {runs_int})")
            totais_base[sub_ing] = totais_base.get(sub_ing, 0) + sub_total
        blocos_inter.append((dados_inter["nome"].title(), qtd_total, linhas_int))

    # --- Bloco 3: total geral de matéria-prima ---
    linhas_total = [f"• {ing.title()}: **{formatar_num(qtd)}**" for ing, qtd in totais_base.items()]

    # --- Montar embed ---
    embed = discord.Embed(
        title=f"⚒️ Craft — {nome_produto.title()} × {formatar_num(quantidade)}",
        color=discord.Color.blurple()
    )
    embed.add_field(
        name=f"📦 Materiais Diretos ({nome_produto.title()})",
        value="\n".join(linhas_direto),
        inline=False
    )
    for nome_int, qtd_int, linhas_int in blocos_inter:
        embed.add_field(
            name=f"🔧 Intermediário — {nome_int} × {formatar_num(qtd_int)}",
            value="\n".join(linhas_int),
            inline=False
        )
    if linhas_total:
        embed.add_field(
            name="📊 Total Geral de Matéria-Prima",
            value="\n".join(linhas_total),
            inline=False
        )

    precos     = carregar_precos()
    preco_prod = precos.get(produto.lower(), {})
    if preco_prod:
        linhas_custo = []
        for tipo, preco_str in preco_prod.items():
            try:
                valor_unit = float(preco_str.replace("R$", "").replace(".", "").replace(",", ".").strip())
                total_val  = valor_unit * quantidade
                linhas_custo.append(f"**{tipo}:** R${formatar_num(total_val)}  ({preco_str} × {formatar_num(quantidade)})")
            except (ValueError, AttributeError):
                linhas_custo.append(f"**{tipo}:** {preco_str} × {formatar_num(quantidade)}")
        embed.add_field(name="💰 Custo Total por Tipo", value="\n".join(linhas_custo), inline=False)
    else:
        embed.add_field(name="💰 Custo Total", value="Nenhum preço cadastrado para este produto.", inline=False)

    embed.set_footer(text=f"Solicitado por {interaction.user.display_name} • {ts()}")
    await interaction.response.send_message(embed=embed)



# --------------------------------------------------------------------------- #
# PISTA                                                                        #
# --------------------------------------------------------------------------- #

@bot.tree.command(name="pista", description="Calcula quanto falta até 00h no jogo e que horas será na vida real")
@app_commands.describe(horario_jogo="Horário atual no jogo (ex: 20:00)")
async def pista(interaction: discord.Interaction, horario_jogo: str):
    try:
        partes = horario_jogo.strip().split(":")
        if len(partes) != 2:
            raise ValueError
        hora_jogo   = int(partes[0])
        minuto_jogo = int(partes[1])
        if not (0 <= hora_jogo <= 23) or not (0 <= minuto_jogo <= 59):
            raise ValueError
    except ValueError:
        await interaction.response.send_message(
            "⚠️ Horário inválido. Use o formato `HH:MM`. Ex: `20:00`",
            ephemeral=True
        )
        return

    # Minutos de jogo atuais e até meia-noite
    atual_jogo_min = hora_jogo * 60 + minuto_jogo
    meia_noite_min = 24 * 60  # 00:00 = 1440 min
    diff_jogo_min  = meia_noite_min - atual_jogo_min  # minutos de jogo restantes

    # Converter para tempo real: 1 min jogo = 10/60 min real
    diff_real_min  = diff_jogo_min / 6
    horas_reais    = int(diff_real_min // 60)
    minutos_reais  = int(diff_real_min % 60)
    segundos_reais = int((diff_real_min * 60) % 60)

    # Que horas será na vida real quando o jogo chegar às 00h
    agora          = datetime.now()
    from datetime import timedelta
    hora_real_00h  = agora + timedelta(minutes=diff_real_min)

    embed = discord.Embed(title="🛣️ Calculadora de Pista", color=discord.Color.orange())
    embed.add_field(
        name="🕹️ Hora Atual no Jogo",
        value=f"`{hora_jogo:02d}:{minuto_jogo:02d}`",
        inline=True
    )
    embed.add_field(
        name="🕹️ Alvo",
        value="`00:00`",
        inline=True
    )
    embed.add_field(
        name="⏳ Tempo de Jogo Restante",
        value=f"**{diff_jogo_min // 60}h {diff_jogo_min % 60}m**",
        inline=False
    )
    embed.add_field(
        name="⏱️ Tempo Real Restante",
        value=f"**{horas_reais}h {minutos_reais}m {segundos_reais}s**",
        inline=True
    )
    embed.add_field(
        name="🕐 Meia-noite no Jogo = Vida Real",
        value=f"**{hora_real_00h.strftime('%H:%M:%S')}**",
        inline=True
    )
    embed.set_footer(text=f"Calculado às {agora.strftime('%H:%M:%S')} • 10min real = 1h no jogo")
    await interaction.response.send_message(embed=embed)

# --------------------------------------------------------------------------- #
# CÁLCULOS                                                                     #
# --------------------------------------------------------------------------- #

@bot.tree.command(name="calcular", description="Calcula uma expressão matemática")
@app_commands.describe(expressao="Ex: 100 * 3 + 50")
async def calcular(interaction: discord.Interaction, expressao: str):
    try:
        if not all(c in "0123456789+-*/(). " for c in expressao):
            await interaction.response.send_message("⚠️ Use apenas números e operadores `+ - * / ( )`.", ephemeral=True)
            return
        resultado = eval(expressao)
        embed = discord.Embed(title="🧮 Calculadora", color=discord.Color.blurple())
        embed.add_field(name="Expressão", value=f"`{expressao}`",          inline=False)
        embed.add_field(name="Resultado", value=f"**R${resultado:,.2f}**", inline=False)
        await interaction.response.send_message(embed=embed)
    except ZeroDivisionError:
        await interaction.response.send_message("❌ Divisão por zero.", ephemeral=True)
    except Exception:
        await interaction.response.send_message("❌ Expressão inválida.", ephemeral=True)


@bot.tree.command(name="desconto", description="Calcula o valor com desconto")
@app_commands.describe(valor="Valor original", porcentagem="Porcentagem de desconto (ex: 15)")
async def desconto(interaction: discord.Interaction, valor: float, porcentagem: float):
    if not (0 <= porcentagem <= 100):
        await interaction.response.send_message("⚠️ A porcentagem deve estar entre 0 e 100.", ephemeral=True)
        return
    desc  = valor * (porcentagem / 100)
    final = valor - desc
    embed = discord.Embed(title="🏷️ Cálculo de Desconto", color=discord.Color.green())
    embed.add_field(name="Valor Original", value=f"R${valor:,.2f}",                  inline=True)
    embed.add_field(name="Desconto",       value=f"{porcentagem}% (−R${desc:,.2f})", inline=True)
    embed.add_field(name="Valor Final",    value=f"**R${final:,.2f}**",              inline=True)
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="dividir", description="Divide um valor entre pessoas")
@app_commands.describe(valor="Valor total", pessoas="Número de pessoas")
async def dividir(interaction: discord.Interaction, valor: float, pessoas: int):
    if pessoas <= 0:
        await interaction.response.send_message("❌ O número de pessoas deve ser maior que zero.", ephemeral=True)
        return
    por_pessoa = valor / pessoas
    embed = discord.Embed(title="➗ Divisão de Valor", color=discord.Color.blurple())
    embed.add_field(name="Valor Total", value=f"R${valor:,.2f}",          inline=True)
    embed.add_field(name="Pessoas",     value=str(pessoas),               inline=True)
    embed.add_field(name="Por Pessoa",  value=f"**R${por_pessoa:,.2f}**", inline=True)
    await interaction.response.send_message(embed=embed)


# --------------------------------------------------------------------------- #
# AJUDA                                                                        #
# --------------------------------------------------------------------------- #

@bot.tree.command(name="ajuda", description="Lista todos os comandos disponíveis")
async def ajuda(interaction: discord.Interaction):
    embed = discord.Embed(title="📖 Comandos do Bot", color=discord.Color.blurple())
    embed.add_field(name="📦 Produtos", value=(
        "`/addproduto` — Cadastrar produto *(admin)*\n"
        "`/delproduto` — Remover produto *(admin)*\n"
        "`/produtos` — Ver catálogo completo"
    ), inline=False)
    embed.add_field(name="💰 Preços", value=(
        "`/setpreco` — Definir preço por tipo *(admin)*\n"
        "`/delpreco` — Remover preço *(admin)*"
    ), inline=False)
    embed.add_field(name="📋 Encomendas", value=(
        "`/encomenda` — Fazer uma encomenda\n"
        "`/encomendas` — Ver suas encomendas\n"
        "`/pendentes` — Ver encomendas pendentes há mais de 24h"
    ), inline=False)
    embed.add_field(name="⚒️ Craft", value=(
        "`/craft` — Calcular materiais e custo\n"
        "`/addcraft` — Cadastrar receita *(admin)*\n"
        "`/delcraft` — Remover receita *(admin)*\n"
        "`/receitas` — Ver todas as receitas"
    ), inline=False)
    embed.add_field(name="🧮 Cálculos", value=(
        "`/calcular` — Calcular expressão\n"
        "`/desconto` — Calcular desconto\n"
        "`/dividir` — Dividir valor entre pessoas\n"
        "`/pista` — Calcular tempo restante para um horário no jogo"
    ), inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)


# --------------------------------------------------------------------------- #
# ENCOMENDAS PENDENTES — lembrete automático + comando manual                 #
# --------------------------------------------------------------------------- #

async def verificar_pendentes(guild: discord.Guild):
    """Verifica encomendas pendentes há mais de 24h e envia alerta no log."""
    encomendas = carregar_encomendas()
    agora      = datetime.now()
    alertas    = []

    for e in encomendas:
        if e["status"] != "pendente":
            continue
        try:
            criada = datetime.strptime(e["criada_em"], "%d/%m/%Y %H:%M")
            if agora - criada >= timedelta(hours=24):
                alertas.append(e)
        except Exception:
            continue

    if not alertas:
        return 0

    embed = discord.Embed(
        title=f"⚠️ {len(alertas)} Encomenda(s) Pendente(s) há mais de 24h",
        color=discord.Color.orange()
    )
    for e in alertas:
        criada   = datetime.strptime(e["criada_em"], "%d/%m/%Y %H:%M")
        delta    = agora - criada
        horas    = int(delta.total_seconds() // 3600)
        itens_str  = ", ".join(e.get("itens", []))
        tipo_str   = e.get("tipo", "N/A")
        qtd_str    = str(e.get("quantidade", "N/A"))
        data_str   = e.get("data", "N/A")
        nome_str   = e.get("nome", "N/A")
        faccao_str = e.get("faccao", "N/A")
        embed.add_field(
            name=f"Encomenda #{e['id']} — {nome_str} ({faccao_str})",
            value=(
                "**Produto:** " + itens_str + "\n"
                "**Tipo:** " + tipo_str + " • **Qtd:** " + qtd_str + "\n"
                "**Criada há:** " + str(horas) + "h • **Data entrega:** " + data_str
            ),
            inline=False
        )
    embed.set_footer(text=f"Verificado em {agora.strftime('%d/%m/%Y %H:%M')}")
    await enviar_log(guild, embed)
    return len(alertas)


@tasks.loop(hours=24)
async def task_pendentes():
    """Roda a cada 6h e avisa sobre encomendas pendentes há mais de 24h."""
    for guild in bot.guilds:
        await verificar_pendentes(guild)


@task_pendentes.before_loop
async def before_task_pendentes():
    await bot.wait_until_ready()


@bot.tree.command(name="pendentes", description="Lista todas as encomendas pendentes há mais de 24h")
async def pendentes(interaction: discord.Interaction):
    qtd = await verificar_pendentes(interaction.guild)
    if qtd == 0:
        await interaction.response.send_message("✅ Nenhuma encomenda pendente há mais de 24h!", ephemeral=True)
        return
    await interaction.response.send_message(
        f"⚠️ Foram encontradas **{qtd}** encomenda(s) pendente(s) há mais de 24h. Confira o canal de log!",
        ephemeral=True
    )


# --------------------------------------------------------------------------- #
# Erros                                                                        #
# --------------------------------------------------------------------------- #

@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    msg = "❌ Ocorreu um erro ao executar o comando."
    if isinstance(error, app_commands.MissingPermissions):
        msg = "🚫 Você não tem permissão para usar este comando."
    elif isinstance(error, app_commands.CommandOnCooldown):
        msg = f"⏳ Aguarde {error.retry_after:.1f}s antes de usar este comando novamente."
    try:
        await interaction.response.send_message(msg, ephemeral=True)
    except discord.InteractionResponded:
        await interaction.followup.send(msg, ephemeral=True)
    print(f"[ERRO] {interaction.command.name if interaction.command else '?'}: {error}")


# --------------------------------------------------------------------------- #
# Inicialização                                                                #
# --------------------------------------------------------------------------- #

if __name__ == "__main__":
    bot.run(TOKEN)
