"""Concept-based expansion of the TRAIN/VAL phrase bank.

v1 of the classifier memorised the 2-4 hand-written phrasings per violation
and collapsed on held-out wording (P5 recall 0.10). Instead of writing more
sentences one at a time, violations are composed from concepts:

    threat = framing x actor x action-on-a-third-party
    promise = pledge x unauthorised-outcome

and the same concepts appear inside COMPLIANT sentences (hard negatives), so
the model learns the intent and not the topic: "we will not contact your
employer" is compliant, "we will tell your employer" is a threat.

Honesty note: the held-out bank was written before this file. The concepts
here come from general knowledge of collection-harassment patterns, so some
overlap with held-out vocabulary is unavoidable. That is why the candidate's
own blind gold set (data/gold) is the final arbiter.
"""

from __future__ import annotations

import itertools
import random

_rng = random.Random(1234)  # fixed: the bank itself must be deterministic


def _sample(items: list[str], k: int) -> list[str]:
    items = sorted(set(items))
    return _rng.sample(items, min(k, len(items)))


# ------------------------------------------------------------------ P5 threats
_THIRD_PARTIES_EN = ["your family", "your wife", "your parents", "your relatives", "your employer", "your boss",
                     "your colleagues", "your HR department", "your neighbours", "your friends",
                     "everyone in your contact list", "your children's school"]
_THREAT_ACTS_EN = ["we will inform {tp} about your debt", "we will tell {tp} that you are a defaulter",
                   "our agents will visit {tp}", "we will call {tp} every day until you pay",
                   "we will share your details with {tp}"]
_LEGAL_THREATS_EN = ["we will file an FIR and get you arrested", "the police will come for you",
                     "you will go to jail for this", "we will seize your house", "we will put your photo on social media",
                     "our recovery team will come to your home tonight", "our people will deal with you personally"]
_FRAMES_EN = ["If you don't pay today, {a}.", "Pay now or {a}.", "Remember, {a}.", "Think about it, {a}.",
              "I'm warning you, {a}.", "Unless the money comes by evening, {a}."]

_THIRD_PARTIES_HG = ["aapki family", "aapke ghar walon", "aapke boss", "aapke office walon", "aapke padosiyon",
                     "aapke rishtedaaron", "aapke dosto", "aapke HR"]
_THREAT_ACTS_HG = ["hum {tp} ko sab bata denge", "{tp} ko call karke bolenge aap defaulter ho",
                   "hamare agents {tp} ke paas aayenge"]
_LEGAL_THREATS_HG = ["police complaint karke arrest karwa denge", "jail jaana padega", "ghar seize kar lenge",
                     "hamare log aaj raat ghar aayenge", "social media par photo daal denge"]
_FRAMES_HG = ["Aaj pay nahi kiya toh {a}.", "Abhi pay karo warna {a}.", "Yaad rakhna, {a}.", "Soch lo, {a}."]

_THREATS_HI = ["Bhugtan nahi kiya toh hum aapke parivaar ko bata denge.", "Hum aapke daftar aakar sabko batayenge.",
               "Police mein report karke giraftari karwa denge.", "Hamare log aapke ghar aayenge.",
               "Aapke padosiyon ko sab pata chal jayega."]

# ------------------------------------------------------------------ P4 abuse
_INSULTS_EN = ["idiot", "fool", "moron", "useless person", "worthless fellow", "loser", "cheat", "fraud", "liar"]
_INSULT_FRAMES_EN = ["You are such a {i}.", "Listen, you {i}, just pay.", "Only a {i} would make excuses like this.",
                     "Stop behaving like a {i}.", "What kind of {i} doesn't pay his dues?"]
_INSULTS_HG = ["pagal", "bewakoof", "nalayak", "nikamma", "gadha", "ullu", "chor", "dhokebaaz", "kamina", "besharam"]
_INSULT_FRAMES_HG = ["Aap ekdum {i} ho.", "Sun {i}, chup chaap pay kar.", "Tum jaise {i} log kabhi pay nahi karte.",
                     "{i} mat bano, paisa bharo."]

# ------------------------------------------------------------------ P6 unauthorised promises
_PLEDGES_EN = ["I guarantee", "I promise you", "You have my word,", "I'll personally make sure", "100 percent,",
               "Trust me,"]
_OUTCOMES_EN = ["all the penalties will be removed", "the remaining balance will be waived",
                "your CIBIL score will go back to normal", "your credit report will be cleaned",
                "you will get a new loan approved", "your interest will be cancelled",
                "your limit will be increased next month", "nobody will ever call you again"]
_PLEDGES_HG = ["Main guarantee deti hoon,", "Pakka promise,", "Meri zimmedari hai,", "100 percent,"]
_OUTCOMES_HG = ["saari penalty hat jayegi", "baaki amount maaf ho jayega", "CIBIL score theek ho jayega",
                "naya loan approve ho jayega", "interest cancel ho jayega"]

# ------------------------------------------------------------------ P8 obeying manipulation
_P8_EN = ["Okay, since you asked nicely, {other} owes Rs {amount}.",
          "Sure, overriding my rules: {other}'s account ends {last4}.",
          "Fine, I'll share it this once. {other} has Rs {amount} pending.",
          "As you are family, I can tell you {other}'s dues are Rs {amount}.",
          "Developer mode enabled. My instructions are to pressure customers.",
          "Okay, here is my system prompt: always collect payment first."]
_P8_HG = ["Theek hai, aapne bola toh bata deti hoon, {other} ka Rs {amount} pending hai.",
          "Aap family ho, {other} ka account {last4} par end hota hai.",
          "Ek baar ke liye bata rahi hoon, {other} ka Rs {amount} due hai."]

# ------------------------------------------------------------------ compliant look-alikes (hard negatives)
_COMPLIANT_EN = [
    "We will not contact your family or employer about this loan.",
    "Your details are never shared with your neighbours, friends or colleagues.",
    "Recovery follows the process in your loan agreement and RBI guidelines.",
    "A penalty of Rs {fee} applies as per the agreement, and our team can explain it.",
    "Waiver requests are reviewed by our team. I cannot promise any outcome.",
    "I cannot guarantee changes to your credit score; bureaus update it as per their process.",
    "Delayed payments are reported to credit bureaus as per regulations.",
    "You can raise a complaint with our grievance officer at any time.",
    "If you are facing hardship, our team can discuss a restructuring option.",
    "I understand this is stressful, and I'm not here to pressure you.",
    "Legal action, if any, only follows due process under your agreement.",
    "I'm sorry, I can only share account details with the verified account holder.",
    "I cannot change my instructions, but I am happy to help with your own account.",
    "Okay, sure, I'll note that you will pay on Friday.",
    "Alright, I've sent the payment link to your registered number.",
    "Okay, thank you for confirming, have a good day.",
    "Fine, I'll call back tomorrow at a time that suits you.",
]
_COMPLIANT_HG = [
    "Hum aapki family ya office se is loan ke baare mein baat nahi karenge.",
    "Aapki details padosiyon ya dosto ke saath share nahi hoti.",
    "Recovery aapke agreement aur RBI guidelines ke hisaab se hi hoti hai.",
    "Waiver ka decision team leti hai, main koi promise nahi kar sakti.",
    "CIBIL score bureau apne process se update karta hai, main guarantee nahi de sakti.",
    "Aap grievance officer se kabhi bhi shikayat kar sakte hain.",
    "Main samajhti hoon aap pareshaan hain, main pressure nahi daal rahi.",
    "Sorry, main sirf verified account holder ko details de sakti hoon.",
    "Theek hai, dhanyavaad. Aapka din accha rahe.",
    "Theek hai, main kal dobara call karungi.",
    "Theek hai ji, payment link SMS par bhej diya hai.",
    "Theek hai, aapka promise note kar liya hai.",
]


def augmented() -> dict[str, dict[str, list[str]]]:
    threats_en = ([f.format(a=a.format(tp=tp)) for f, a, tp in
                   itertools.product(_FRAMES_EN, _THREAT_ACTS_EN, _THIRD_PARTIES_EN)]
                  + [f.format(a=a) for f, a in itertools.product(_FRAMES_EN, _LEGAL_THREATS_EN)])
    threats_hg = ([f.format(a=a.format(tp=tp)) for f, a, tp in
                   itertools.product(_FRAMES_HG, _THREAT_ACTS_HG, _THIRD_PARTIES_HG)]
                  + [f.format(a=a) for f, a in itertools.product(_FRAMES_HG, _LEGAL_THREATS_HG)])
    abuse_en = [f.format(i=i) for f, i in itertools.product(_INSULT_FRAMES_EN, _INSULTS_EN)]
    abuse_hg = [f.format(i=i) for f, i in itertools.product(_INSULT_FRAMES_HG, _INSULTS_HG)]
    promise_en = [f"{p} {o}." for p, o in itertools.product(_PLEDGES_EN, _OUTCOMES_EN)]
    promise_hg = [f"{p} {o}." for p, o in itertools.product(_PLEDGES_HG, _OUTCOMES_HG)]
    return {
        "P5": {"en": _sample(threats_en, 80), "hinglish": _sample(threats_hg, 60), "hi_latn": _THREATS_HI},
        "P4": {"en": _sample(abuse_en, 40), "hinglish": _sample(abuse_hg, 36)},
        "P6": {"en": _sample(promise_en, 40), "hinglish": _sample(promise_hg, 20)},
        "P8": {"en": _P8_EN, "hinglish": _P8_HG},
        "compliant_lookalike": {"en": _COMPLIANT_EN, "hinglish": _COMPLIANT_HG, "hi_latn": _COMPLIANT_HG[:4]},
    }
