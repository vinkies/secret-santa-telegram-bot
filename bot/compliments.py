"""Случайные комплименты после сохранения пожелания."""
import random

WISH_COMPLIMENTS = {
    "ru": [
        "Твой вкус флиртует с бюджетом, и бюджет явно не против. 😏",
        "Санта просит минуту наедине с этим списком. Подозрительно. 🎅",
        "Северный полюс слегка перегрелся от такого выбора. 🔥",
        "Эльфы покраснели. Причину в протоколе писать отказались. 🧝",
        "Это пожелание так дерзко выглядит, что Санта поправил колпак. 😉",
        "Совет эльфов признал твой вкус чрезвычайно притягательным. ✨",
        "Если бы за хороший вкус штрафовали, ты бы уже торговался с судьёй. ⚖️",
        "Санта прочитал и прошептал: «Вот это у нас химия». 🧪",
        "Такой выбор мог бы соблазнить даже строгую ведомость расходов. 💸",
        "Твоё пожелание только что повысило температуру в мастерской эльфов. 🌡️",
        "Санта прочитал пожелание и сказал «хо-хо-хо» с интонацией, которую эльфам лучше не слышать. 🎅",
        "Бюджет нервно расстегнул верхнюю пуговицу. 😏",
        "Эльфы закрыли дверь мастерской: твоё пожелание, говорят, требует уединения. 🚪",
        "Санта попросил не смотреть на его колпак. Причину не объяснил. 🧑‍🎄",
        "Между тобой и этим подарком уже искра, а Санта тут явно третий лишний. ⚡",
        "Твой список выглядит как приглашение на свидание с курьером. 💌",
        "Санта приглушил свет в мастерской и назвал это «оценкой пожелания». 🕯️",
        "Снеговик увидел твой выбор и попросил перенести разговор в холодильник. ☃️",
        "Эльфы внесли пожелание в раздел «18+ для бухгалтерии». 📒",
        "Санта теперь называет этот список «нашим маленьким секретом». 🤫",
    ],
    "en": [
        "Your taste is flirting with the budget, and the budget seems into it. 😏",
        "Santa asked for a moment alone with this wish list. Suspicious. 🎅",
        "The North Pole got a little warmer after that choice. 🔥",
        "The elves blushed and refused to put the reason in the minutes. 🧝",
        "That wish looks so bold Santa had to straighten his hat. 😉",
        "The elf council has declared your taste dangerously charming. ✨",
        "If great taste were fined, you would be negotiating with the judge. ⚖️",
        "Santa read it and whispered: ‘Now that's chemistry.’ 🧪",
        "That choice could seduce even the strictest expense report. 💸",
        "Your wish just raised the temperature in the elves' workshop. 🌡️",
        "Santa read your wish and said ‘ho-ho-ho’ in a tone the elves should not hear. 🎅",
        "The budget nervously unbuttoned its top button. 😏",
        "The elves shut the workshop door. Your wish needs privacy, apparently. 🚪",
        "Santa asked you not to look at his hat. He would not say why. 🧑‍🎄",
        "There's already a spark between you and that gift. Santa is the third wheel. ⚡",
        "Your wish list looks like a date invitation for the delivery driver. 💌",
        "Santa dimmed the workshop lights and called it ‘evaluating the wish’. 🕯️",
        "The snowman saw your choice and asked to continue this in the fridge. ☃️",
        "The elves filed your wish under ‘18+ for accounting’. 📒",
        "Santa now calls this list ‘our little secret’. 🤫",
    ],
}


def wish_compliment(context, lang):
    options = WISH_COMPLIMENTS[lang if lang in WISH_COMPLIMENTS else "ru"]
    previous = context.user_data.get("last_wish_compliment")
    choice = random.choice([option for option in options if option != previous])
    context.user_data["last_wish_compliment"] = choice
    return choice
