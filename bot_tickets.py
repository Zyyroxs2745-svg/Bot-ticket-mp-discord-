import asyncio
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()  # lit le fichier .env

TOKEN = os.environ["DISCORD_TOKEN"]
CATEGORIE_ID = int(os.environ["CATEGORIE_ID"])  # catégorie privée réservée au staff

intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents,
    help_command=None,
    allowed_mentions=discord.AllowedMentions.none(),
    activity=discord.Activity(type=discord.ActivityType.watching, name="les tickets en MP"),
)

verrou = asyncio.Lock()  # évite deux tickets si la personne envoie deux messages d'un coup


def creer_embed(auteur, message):
    texte = message.content
    embed = discord.Embed(description=texte, color=0xC61505)
    photo = None if auteur == "Staff" else message.author.display_avatar.url
    embed.set_author(name=auteur, icon_url=photo)
    liens = [p.url for p in message.attachments]
    if liens:
        embed.add_field(name="Pièces jointes", value="\n".join(liens)[:1024])
    return embed


async def trouver_ticket(user):
    categorie = bot.get_channel(CATEGORIE_ID)
    for salon in categorie.text_channels:
        if salon.topic == str(user.id):
            return salon, False
    salon = await categorie.create_text_channel(f"ticket-{user.name}", topic=str(user.id))
    aide = await salon.send(
        f"Nouveau ticket de {user} ({user.id}).\n\n"
        "Commandes du staff :\n"
        "!r message : répondre au membre\n"
        "!prendre : prendre le ticket en charge\n"
        "!attente : mettre en attente\n"
        "!encours : reprendre le ticket\n"
        "!resolu : marquer comme résolu\n"
        "!clear : effacer les messages du bot dans le MP du membre\n"
        "!fermer : fermer le ticket\n"
        "Les messages sans commande restent entre membres du staff."
    )
    try:
        await aide.pin()
    except discord.HTTPException:
        print("Impossible d'épingler : donne au bot la permission Épingler des messages.")
    return salon, True


@bot.event
async def on_ready():
    print(f"Connecté : {bot.user}")
    if isinstance(bot.get_channel(CATEGORIE_ID), discord.CategoryChannel):
        print("Catégorie trouvée, envoie un MP au bot.")
    else:
        print("Catégorie introuvable : vérifie CATEGORIE_ID et les permissions du bot.")


@bot.event
async def on_message(message):
    if message.author.bot:
        return
    if message.guild is not None:
        await bot.process_commands(message)
        return
    if not message.content and not message.attachments:
        await message.channel.send("Envoie du texte ou un fichier.")
        return
    async with verrou:
        salon, nouveau = await trouver_ticket(message.author)
    await salon.send(embed=creer_embed(str(message.author), message))
    if nouveau:
        await message.channel.send("Ton ticket est ouvert. Le staff te répondra ici.")


def dans_un_ticket(ctx):
    salon = ctx.channel
    return getattr(salon, "category_id", None) == CATEGORIE_ID and (salon.topic or "").isdigit()


@bot.command(name="r")
@commands.check(dans_un_ticket)
async def repondre(ctx, *, texte=""):
    if not texte and not ctx.message.attachments:
        await ctx.send("Écris : !r ton message")
        return
    ctx.message.content = texte
    try:
        user = await bot.fetch_user(int(ctx.channel.topic))
        await user.send(embed=creer_embed("Staff", ctx.message))
    except discord.HTTPException:
        await ctx.send("Impossible d'envoyer le MP (MP fermés ou membre parti).")
        return
    await ctx.send("Réponse envoyée.")


@bot.command()
@commands.check(dans_un_ticket)
async def fermer(ctx):
    try:
        user = await bot.fetch_user(int(ctx.channel.topic))
        await user.send("Ton ticket est fermé.")
    except discord.HTTPException:
        pass
    await ctx.channel.delete()


async def changer_statut(ctx, statut, message_membre):
    try:
        user = await bot.fetch_user(int(ctx.channel.topic))
        await user.send(message_membre)
    except discord.HTTPException:
        await ctx.send("Impossible de prévenir le membre en MP.")
    await ctx.send(f"Statut du ticket : {statut}.")
    # Discord limite le renommage à 2 fois par 10 minutes
    await ctx.channel.edit(name=f"{statut}-{ctx.channel.name.split('-', 1)[-1]}")


@bot.command()
@commands.check(dans_un_ticket)
async def prendre(ctx):
    await ctx.send(f"Ticket pris en charge par {ctx.author.display_name}.")
    await changer_statut(ctx, "encours", "Un membre du staff s'occupe de ton ticket.")


@bot.command()
@commands.check(dans_un_ticket)
async def attente(ctx):
    await changer_statut(ctx, "attente", "Ton ticket est en attente, on revient vers toi.")


@bot.command()
@commands.check(dans_un_ticket)
async def encours(ctx):
    await changer_statut(ctx, "encours", "Ton ticket est de nouveau en cours.")


@bot.command()
@commands.check(dans_un_ticket)
async def resolu(ctx):
    await changer_statut(ctx, "resolu", "Ton ticket est marqué comme résolu. Réponds ici si besoin.")


@bot.command()
@commands.check(dans_un_ticket)
async def clear(ctx):
    nombre = 0
    try:
        user = await bot.fetch_user(int(ctx.channel.topic))
        dm = await user.create_dm()
        async for message in dm.history(limit=None):
            if message.author == bot.user:  # Discord interdit de supprimer ceux du membre
                await message.delete()
                nombre += 1
    except discord.HTTPException:
        await ctx.send("Impossible de finir le nettoyage du MP.")
    await ctx.send(f"{nombre} message(s) du bot supprimé(s) dans le MP.")


bot.run(TOKEN)
