from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel

from ... import config
from .. import theme
from ..theme import Glyph, glyph_pixmap
from ..widgets import Card, PageHeader, StatCard, label, make_button
from .base import Page


class ActionCard(Card):
    def __init__(self, glyph, title, text, button):
        super().__init__(margins=22, spacing=10)
        icon = QLabel()
        icon.setPixmap(glyph_pixmap(glyph, theme.ACCENT, 28))
        self.body.addWidget(icon)
        self.body.addWidget(label(title, "H2"))
        self.body.addWidget(label(text, "Muted", wrap=True))
        self.body.addStretch()
        row = QHBoxLayout()
        row.addWidget(button)
        row.addStretch()
        self.body.addLayout(row)


class HomePage(Page):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.root.addWidget(PageHeader("Welcome", "Train faces, then recognize them live from your camera."))

        stats = QHBoxLayout()
        stats.setSpacing(16)
        self.people = StatCard(Glyph.PEOPLE, "People enrolled")
        self.samples = StatCard(Glyph.CONTACT, "Face samples", theme.SUCCESS)
        self.threshold = StatCard(Glyph.SHIELD, "Match threshold", theme.WARNING)
        for card in (self.people, self.samples, self.threshold):
            stats.addWidget(card)
        self.root.addLayout(stats)

        grid = QGridLayout()
        grid.setSpacing(16)
        start = make_button("Start recognition", Glyph.PLAY, "primary")
        start.clicked.connect(lambda: ctx.go("recognize", autostart=True))
        train = make_button("Train a face", Glyph.ADD)
        train.clicked.connect(lambda: ctx.go("train"))
        people = make_button("Manage people", Glyph.PEOPLE)
        people.clicked.connect(lambda: ctx.go("people"))
        grid.addWidget(ActionCard(Glyph.VIDEO, "Live recognition",
                                  "Open the camera and see who it recognizes in real time.", start), 0, 0)
        grid.addWidget(ActionCard(Glyph.CAMERA, "Train a face",
                                  "Add someone from a short camera session or from existing photos.", train), 0, 1)
        grid.addWidget(ActionCard(Glyph.PEOPLE, "People",
                                  "Review who is enrolled, add more samples, or remove someone.", people), 0, 2)
        self.root.addLayout(grid)

        tips = Card(margins=22, spacing=8)
        tips.body.addWidget(label("Tips for accurate recognition", "H2"))
        for tip in ("Train each person with 20+ samples in different lighting.",
                    "Mix live camera samples with a few clear photos.",
                    "If strangers get recognized, raise the match threshold in Settings.",
                    "If you show up as Unknown, add more samples or lower the threshold slightly."):
            tips.body.addWidget(label(f"•  {tip}", "Muted", wrap=True))
        self.root.addWidget(tips)
        self.root.addStretch()

    def on_enter(self, **_):
        db = self.ctx.db
        self.people.set_value(len(db.people))
        self.samples.set_value(db.total_samples())
        self.threshold.set_value(f"{config.MATCH_THRESHOLD:.0%}")
