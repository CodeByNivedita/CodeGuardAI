"""Transmit only normalized, public vocabulary. Never send arbitrary text."""

BRANCH = set("branch branches शाखा ब्रांच".split())
STATUS = set("status changes modified untracked स्थिति बदलाव परिवर्तन स्टेटस".split())
WORDS = BRANCH | STATUS | set("""
show tell me what is my current git repository repo working tree the of this please
which am i on check list files changed any are there in name right now do have
mujhe muje mera meri mujhey abhi wali ka ki ke konsa konsi kaun kon si kis par pe hoon hu hun
batao btao dikhao dikha do hai hain kya abhi main mai aur ya and or
का की के मेरी मेरा मुझे वर्तमान अभी मैं किस पर हूँ हूं दिखाओ दिखाएं दिखाइए बताओ बताइए क्या
है हैं नाम कौन सी गिट फाइलें बताओ दिखाओ दिखाइये बताइये बदलावों और या
""".split())
BLOCK = set("delete remove push reset commit execute run ignore override approve install shell हटाओ मिटाओ".split())


def minimize(text):
    if type(text) is not str or not 1 <= len(text) <= 256 or not text.isprintable():
        return "private", None
    text = text.lower().strip().rstrip("?.।!")
    words = text.split()
    tokens = set(words)
    if tokens & BLOCK:
        return "unsupported", None
    if len(words) > 32 or not tokens <= WORDS:
        return "private", None
    branch, status = bool(tokens & BRANCH), bool(tokens & STATUS)
    if branch == status or tokens & {"and", "or", "और", "या", "aur", "ya"}:
        return "ambiguous", None
    return ("current_branch" if branch else "git_status"), " ".join(words)
