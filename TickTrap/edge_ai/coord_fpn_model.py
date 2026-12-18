"""
TickTrap Edge AI - Koordinat Bazlı Nesne & Kene Olasılık Ağı (CoordinateFomoFPN)

Mimari:
  MobileNetV2 omurgasından 3 farklı uzamsal ölçek (1/8 P3=40x40, 1/16 P4=20x20, 1/32 P5=10x10)
  alınır ve yukarıdan-aşağıya Özellik Piramidi (FPN) ile 40x40 koordinat ızgarasında birleştirilir.

Her (gy, gx) koordinat hücresi için doğrudan şu değerleri üretir:
  - heatmap[0, gy, gx] : Bu (X, Y) koordinatında KENE merkezi bulunma olasılığı [0..1]
  - heatmap[1, gy, gx] : Bu (X, Y) koordinatında FARKLI CANLI merkezi bulunma olasılığı [0..1]
  - wh[0..1, gy, gx]   : Hedefin normalize genişlik ve yüksekliği (w, h)
  - offset[0..1, gy, gx]: Hücre içi alt-piksel (dx, dy) koordinat düzeltmesi
"""

from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision import models

COORD_INPUT_SIZE = 320
COORD_STRIDE = 8
COORD_GRID = COORD_INPUT_SIZE // COORD_STRIDE  # 40x40 yoğun koordinat ızgarası


class DepthwiseSepConv(nn.Module):
    def __init__(self, ch: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(ch, ch, kernel_size=3, padding=1, groups=ch, bias=False),
            nn.BatchNorm2d(ch),
            nn.Hardswish(inplace=True),
            nn.Conv2d(ch, ch, kernel_size=1, bias=False),
            nn.BatchNorm2d(ch),
            nn.Hardswish(inplace=True),
        )

    def forward(self, x):
        return self.net(x)


class CoordinateFomoFPN(nn.Module):
    def __init__(self, pretrained_backbone: bool = False):
        super().__init__()
        ckpt_cache = Path.home() / ".cache" / "torch" / "hub" / "checkpoints" / "mobilenet_v2-b0353104.pth"
        base = models.mobilenet_v2(weights=None)
        if pretrained_backbone and ckpt_cache.exists():
            base.load_state_dict(torch.load(ckpt_cache, map_location="cpu", weights_only=True))

        # MobileNetV2 katman kırılımları:
        # [:7]   -> stride 8  (40x40, 32 kanal)  - Küçük kene koordinat hassasiyeti
        # [7:14] -> stride 16 (20x20, 96 kanal)  - Orta ölçek bacak/gövde yapısı
        # [14:18]-> stride 32 (10x10, 320 kanal) - Küresel bağlam (el/parmak/ağaç vs kene ayrımı)
        self.stage_p3 = base.features[:7]
        self.stage_p4 = base.features[7:14]
        self.stage_p5 = base.features[14:18]

        fpn_ch = 64
        self.lat5 = nn.Conv2d(320, fpn_ch, kernel_size=1)
        self.lat4 = nn.Conv2d(96, fpn_ch, kernel_size=1)
        self.lat3 = nn.Conv2d(32, fpn_ch, kernel_size=1)

        self.smooth4 = DepthwiseSepConv(fpn_ch)
        self.smooth3 = DepthwiseSepConv(fpn_ch)

        # Ortak koordinat özellik çıkarıcı
        self.head_neck = DepthwiseSepConv(fpn_ch)

        # 1) Koordinat Olasılık Haritası Başlığı (2 Kanal: 0=tick, 1=not_tick)
        self.hm_head = nn.Sequential(
            nn.Conv2d(fpn_ch, fpn_ch, kernel_size=3, padding=1),
            nn.Hardswish(inplace=True),
            nn.Conv2d(fpn_ch, 2, kernel_size=1),
        )
        # Focal loss başlangıç dengesi (bias = -2.19 -> başlangıç olasılığı ~0.10)
        nn.init.constant_(self.hm_head[-1].bias, -2.19)

        # 2) Kutu Boyutu (w, h) Başlığı
        self.wh_head = nn.Sequential(
            nn.Conv2d(fpn_ch, 32, kernel_size=3, padding=1),
            nn.Hardswish(inplace=True),
            nn.Conv2d(32, 2, kernel_size=1),
            nn.Sigmoid(),
        )

        # 3) Hücre İçi Alt-Piksel Ofset (dx, dy) Başlığı
        self.off_head = nn.Sequential(
            nn.Conv2d(fpn_ch, 32, kernel_size=3, padding=1),
            nn.Hardswish(inplace=True),
            nn.Conv2d(32, 2, kernel_size=1),
            nn.Sigmoid(),
        )

    def forward(self, x):
        c3 = self.stage_p3(x)   # (B, 32, 40, 40)
        c4 = self.stage_p4(c3)  # (B, 96, 20, 20)
        c5 = self.stage_p5(c4)  # (B, 320, 10, 10)

        p5 = self.lat5(c5)
        p4 = self.smooth4(self.lat4(c4) + F.interpolate(p5, size=c4.shape[-2:], mode="bilinear", align_corners=False))
        p3 = self.smooth3(self.lat3(c3) + F.interpolate(p4, size=c3.shape[-2:], mode="bilinear", align_corners=False))

        feat = self.head_neck(p3)
        hm = torch.sigmoid(self.hm_head(feat))
        wh = self.wh_head(feat)
        off = self.off_head(feat)
        return hm, wh, off
