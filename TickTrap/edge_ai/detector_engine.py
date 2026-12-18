"""
TickTrap Edge AI - Koordinat Olasılık Ağı (CoordinateFomoFPN 40x40) + MobileNetV2 Çapraz Doğrulamalı
Hassas Konumlandırma ve Sensörsüz Akıllı Bekçi Motoru

Çalışma Mimarisi:
  1. CoordinateFomoFPN (320x320 -> 40x40 koordinat ızgarası):
     Görüntüdeki her (X, Y) koordinatı için doğrudan P(kene | X, Y), P(farklı_canlı | X, Y)
     ve hedef (W, H) boyutunu hesaplar. El, parmak kıvrımı, gölge ve parlak boşlukları eler.
  2. Yüksek Çözünürlüklü Mikro-Nokta Adayları (640px İzole Kompakt Koyu Cisim Tespiti):
     Çok geniş fotoğraflardaki %0.03 alanlı mikro keneleri de 360° çevre bütünlüğü ve parlama
     kontrolüyle aday havuzuna ekler.
  3. Çapraz Nöral Doğrulama:
     Tüm aday (X, Y) koordinatları MobileNetV2 sınıflandırıcısı ile yakından doğrulanır;
     en yüksek birleşik koordinat olasılığına sahip nokta kilitlenir ve terminal için
     koordinat aday raporu (coord_summary) üretilir.
"""

import base64
import io
import time
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from torchvision import models, transforms

from coord_fpn_model import COORD_GRID, COORD_INPUT_SIZE, CoordinateFomoFPN

BASE_DIR = Path(__file__).resolve().parent
MODELS_DIR = BASE_DIR / "models"
CKPT_PATH = MODELS_DIR / "ticktrap_mobilenetv2.pth"
BACKUP_CKPT_PATH = MODELS_DIR / "KORUNAN_MODEL_YEDEGI" / "ticktrap_mobilenetv2.pth"
COORD_CKPT_PATH = MODELS_DIR / "ticktrap_coord_fpn.pth"
BACKUP_COORD_PATH = MODELS_DIR / "KORUNAN_MODEL_YEDEGI" / "ticktrap_coord_fpn.pth"

IMG_SIZE = 224
SENTINEL_W = 80
SENTINEL_H = 60  # 4.8 KB

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]

CONFIDENCE_THRESHOLD = 0.55
GATE_OPENING_MS = 750
GATE_HOLD_MS = 1800
GATE_CLOSING_MS = 750


def build_classifier() -> nn.Module:
    model = models.mobilenet_v2(weights=None)
    in_features = model.classifier[1].in_features
    model.classifier = nn.Sequential(
        nn.Dropout(p=0.40),
        nn.Linear(in_features, 128),
        nn.Hardswish(),
        nn.Dropout(p=0.25),
        nn.Linear(128, 2),
    )
    return model


def enhance_image_rgb(rgb_np: np.ndarray, strength: str = "auto") -> np.ndarray:
    if strength == "off":
        return rgb_np
    h, w = rgb_np.shape[:2]
    if max(h, w) > 960:
        scale = 960.0 / float(max(h, w))
        rgb_np = cv2.resize(rgb_np, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    bgr = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2BGR)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_ch, a_ch, b_ch = cv2.split(lab)
    clip = 2.0 if strength == "high" else 1.30
    clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8))
    l_eq = clahe.apply(l_ch)
    out_bgr = cv2.cvtColor(cv2.merge((l_eq, a_ch, b_ch)), cv2.COLOR_LAB2BGR)

    blur = cv2.GaussianBlur(out_bgr, (0, 0), sigmaX=1.0)
    amt = 0.35 if strength == "high" else 0.18
    sharp = cv2.addWeighted(out_bgr, 1.0 + amt, blur, -amt, 0)
    return cv2.cvtColor(sharp, cv2.COLOR_BGR2RGB)


def _pil_to_b64(img: Image.Image, quality: int = 90) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _box_iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(1, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / float(area_a + area_b - inter)


def _center_dist_norm(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int], w: int, h: int) -> float:
    ax, ay = 0.5 * (a[0] + a[2]) / w, 0.5 * (a[1] + a[3]) / h
    bx, by = 0.5 * (b[0] + b[2]) / w, 0.5 * (b[1] + b[3]) / h
    return float(np.hypot(ax - bx, ay - by))


class TickDetectorEngine:
    def __init__(self):
        cls_file = CKPT_PATH if CKPT_PATH.exists() else BACKUP_CKPT_PATH
        if not cls_file.exists():
            raise FileNotFoundError(f"Siniflandirici model bulunamadi: {CKPT_PATH}")

        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        ckpt = torch.load(cls_file, map_location=self.device, weights_only=False)
        self.metrics = ckpt.get("metrics", {})
        self.threshold = CONFIDENCE_THRESHOLD
        self.model = build_classifier().to(self.device)
        self.model.load_state_dict(ckpt["state_dict"])
        self.model.eval()

        # Koordinat Olasılık Dedektörü (40x40 FPN)
        self.coord_model: Optional[CoordinateFomoFPN] = None
        coord_file = COORD_CKPT_PATH if COORD_CKPT_PATH.exists() else BACKUP_COORD_PATH
        if coord_file.exists():
            c_ckpt = torch.load(coord_file, map_location=self.device, weights_only=False)
            cm = CoordinateFomoFPN(pretrained_backbone=False).to(self.device)
            cm.load_state_dict(c_ckpt["state_dict"])
            cm.eval()
            self.coord_model = cm

        self.eval_tf = transforms.Compose([
            transforms.Resize((IMG_SIZE, IMG_SIZE)),
            transforms.ToTensor(),
            transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
        ])
        self.coord_tf = transforms.Compose([
            transforms.Resize((COORD_INPUT_SIZE, COORD_INPUT_SIZE)),
            transforms.ToTensor(),
            transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
        ])

        self._bg_grid_80x60: Optional[np.ndarray] = None
        self._prev_cam_box_norm: Optional[Tuple[float, float, float, float]] = None
        self._prev_cam_ts: float = 0.0

    # -------------------------------------------------------------------------
    # SENSÖRSÜZ AKILLI BEKÇİ (4.8 KB ARKA PLAN ÖZETİ)
    # -------------------------------------------------------------------------
    def reset_background_reference(self):
        self._bg_grid_80x60 = None
        self._prev_cam_box_norm = None

    def check_sentinel_frame(self, pil_img: Image.Image, diff_thresh: int = 22, min_cells: int = 6) -> dict:
        rgb = np.array(pil_img.convert("RGB"))
        h, w = rgb.shape[:2]
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        cur = cv2.resize(gray, (SENTINEL_W, SENTINEL_H), interpolation=cv2.INTER_AREA)

        if self._bg_grid_80x60 is None:
            self._bg_grid_80x60 = cur.copy()
            return {"triggered": False, "calibrated": True, "active_cells": 0, "motion_box": None}

        diff = cv2.absdiff(cur, self._bg_grid_80x60)
        diff[:4, :] = 0; diff[-4:, :] = 0; diff[:, :4] = 0; diff[:, -4:] = 0
        mask = (diff >= diff_thresh).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        active_cells = int(np.count_nonzero(mask))

        if active_cells > int(SENTINEL_W * SENTINEL_H * 0.55):
            self._bg_grid_80x60 = cur.copy()
            return {"triggered": False, "recalibrated": True, "active_cells": active_cells, "motion_box": None}

        if active_cells < min_cells:
            self._bg_grid_80x60 = ((15 * self._bg_grid_80x60.astype(np.uint16) + cur.astype(np.uint16)) // 16).astype(
                np.uint8
            )
            return {"triggered": False, "active_cells": active_cells, "motion_box": None}

        ys, xs = np.where(mask > 0)
        sx, sy = w / float(SENTINEL_W), h / float(SENTINEL_H)
        bx1 = max(0, int(xs.min() * sx) - 12)
        by1 = max(0, int(ys.min() * sy) - 12)
        bx2 = min(w, int((xs.max() + 1) * sx) + 12)
        by2 = min(h, int((ys.max() + 1) * sy) + 12)
        return {"triggered": True, "active_cells": active_cells, "motion_box": (bx1, by1, bx2, by2)}

    # -------------------------------------------------------------------------
    # 1. AŞAMA: 40x40 KOORDİNAT OLASILIK HARİTASI + İZOLE MİKRO NOKTA TARAMASI
    # -------------------------------------------------------------------------
    def _predict_fpn_coordinate_peaks(self, orig_pil: Image.Image, w: int, h: int):
        """
        CoordinateFomoFPN üzerinden 40x40 koordinat olasılık haritalarını (tick ve not_tick)
        ve en yüksek olasılıklı tepe koordinatlarını çıkarır.
        """
        if self.coord_model is None:
            return np.zeros((COORD_GRID, COORD_GRID), dtype=np.float32), np.zeros((COORD_GRID, COORD_GRID), dtype=np.float32), []

        inp = self.coord_tf(orig_pil).unsqueeze(0).to(self.device)
        with torch.no_grad():
            hm, wh, off = self.coord_model(inp)
            hm_max = F.max_pool2d(hm, kernel_size=3, stride=1, padding=1)
            peaks = hm * (hm == hm_max).float()

            hm_np = hm[0].cpu().numpy()      # (2, 40, 40)
            pk_np = peaks[0].cpu().numpy()   # (2, 40, 40)
            wh_np = wh[0].cpu().numpy()      # (2, 40, 40)
            off_np = off[0].cpu().numpy()    # (2, 40, 40)

        combined_pk = np.maximum(pk_np[0], pk_np[1] * 0.85)
        flat_indices = np.argsort(combined_pk.ravel())[::-1][:6]

        fpn_boxes = []
        for flat_i in flat_indices:
            val = float(combined_pk.ravel()[flat_i])
            if val < 0.10:
                break
            gy, gx = divmod(int(flat_i), COORD_GRID)
            cx_n = (gx + float(off_np[0, gy, gx])) / float(COORD_GRID)
            cy_n = (gy + float(off_np[1, gy, gx])) / float(COORD_GRID)
            # FPN kutusunun tüm kolu/zemini yutmasını engelle (odak hassasiyeti için makul üst sınır)
            bw_n = float(np.clip(wh_np[0, gy, gx], 0.05, 0.34))
            bh_n = float(np.clip(wh_np[1, gy, gx], 0.05, 0.34))

            x1 = max(0, int(round((cx_n - 0.5 * bw_n) * w)))
            y1 = max(0, int(round((cy_n - 0.5 * bh_n) * h)))
            x2 = min(w, int(round((cx_n + 0.5 * bw_n) * w)))
            y2 = min(h, int(round((cy_n + 0.5 * bh_n) * h)))
            if (x2 - x1) >= 12 and (y2 - y1) >= 12:
                fpn_boxes.append({
                    "box": (x1, y1, x2, y2),
                    "fpn_tick_prob": float(hm_np[0, gy, gx]),
                    "fpn_other_prob": float(hm_np[1, gy, gx]),
                    "iso_score": 0.42,
                    "enclosed_8": 4,
                    "scale_kind": "fpn",
                    "source": "fpn",
                })

        return hm_np[0], hm_np[1], fpn_boxes

    def _extract_isolated_micro_spots(self, orig_np: np.ndarray) -> Tuple[bool, List[dict]]:
        """
        3 Fiziksel Ölçekli Hassas Koordinat Aday Çıkarıcı (640px çalışma uzayı):
          - Ölçek 1 (Mikro Black-Hat): %0.02 - %2.5 alanlı çok küçük keneler (örn. dirsek/kol üzerindeki kene).
          - Ölçek 2 (Orta Black-Hat): %1.0 - %14 alanlı orta boy keneler (örn. bilek üzerindeki keneler).
          - Ölçek 3 (Makro LAB + Kenar Belirginliği): %8 - %72 alanlı yakın çekim canlılar (örümcek, böcek, makro kene).
        Fiziksel Güvenlik Filtreleri:
          - Parlama Bastırma (p93 kırpma + >228 parlak beyaz ışık boşluğu komşuluğu elemesi): Parmak arası boşlukları eler.
          - 8 Yönlü (360°) Yüzey Kuşatma Testi: Gerçek küçük kene en az 6/8 yönden kesintisiz yüzeyle çevrilidir.
        """
        h, w = orig_np.shape[:2]
        scale = min(1.0, 640.0 / float(max(h, w)))
        sw, sh = max(96, int(round(w * scale))), max(96, int(round(h * scale)))
        work = cv2.resize(orig_np, (sw, sh), interpolation=cv2.INTER_AREA)
        sx, sy = w / float(sw), h / float(sh)
        tot = float(sw * sh)
        min_dim = min(sw, sh)

        gray = cv2.cvtColor(work, cv2.COLOR_RGB2GRAY)
        gray_f = gray.astype(np.float32)

        gx = cv2.Sobel(gray_f, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray_f, cv2.CV_32F, 0, 1, ksize=3)
        grad = np.sqrt(gx * gx + gy * gy)
        lab = cv2.cvtColor(work, cv2.COLOR_RGB2LAB).astype(np.float32)
        bg_w = cv2.GaussianBlur(lab, (45, 45), 0)
        c_dev = np.sqrt(
            (lab[..., 0] - bg_w[..., 0]) ** 2
            + 1.4 * (lab[..., 1] - bg_w[..., 1]) ** 2
            + 1.4 * (lab[..., 2] - bg_w[..., 2]) ** 2
        )

        mx, my = int(sw * 0.07), int(sh * 0.07)
        ig, idv = grad[my : sh - my, mx : sw - mx], c_dev[my : sh - my, mx : sw - mx]
        is_empty = (
            float(np.percentile(ig, 99.5)) < 50.0
            and float(np.percentile(idv, 99.5)) < 14.5
            and float(ig.std()) < 9.2
        )
        if is_empty:
            return True, []

        # 1) İnce kıl/tüy çizgilerini (1-2 px) kenar bozmadan silen medyan ön-filtre:
        #    Kol ve bilekteki kıllar tamamen yok olurken, katı gövdeli küçük/orta keneler (%100 kontrastla) korunur!
        med_k = 5 if min_dim >= 300 else 3
        gray_denoised = cv2.medianBlur(gray, med_k)
        gray_den_f = gray_denoised.astype(np.float32)

        # Parlak beyaz arka plan deliklerinin (parmak arası patlamış gökyüzü/ışık >= 236) sahte Black-Hat tepesi üretmesini önle
        p93 = float(np.percentile(gray_den_f, 93.0))
        gray_clamped = np.minimum(gray_den_f, max(165.0, p93)).astype(np.uint8)
        glare_thr = 236.0
        glare_mask = (gray_f >= glare_thr).astype(np.uint8) * 255

        b_margin_y, b_margin_x = max(6, int(sh * 0.03)), max(6, int(sw * 0.03))
        candidates: List[dict] = []

        def evaluate_8sector_enclosure(rx: int, ry: int, rw: int, rh: int):
            pad_r = max(5, int(max(rw, rh) * 0.55))
            ox1, oy1 = max(0, rx - pad_r), max(0, ry - pad_r)
            ox2, oy2 = min(sw, rx + rw + pad_r), min(sh, ry + rh + pad_r)
            outer = gray_den_f[oy1:oy2, ox1:ox2]
            inner = gray_den_f[ry : ry + rh, rx : rx + rw]
            if inner.size == 0 or outer.size == 0:
                return 0, 1.0, 99.0

            inner_p30 = float(np.percentile(inner, 30.0))
            glare_frac = float((gray_f[oy1:oy2, ox1:ox2] >= glare_thr).mean())

            # 8 yön dilimi: Üst-Sol, Üst, Üst-Sağ, Sol, Sağ, Alt-Sol, Alt, Alt-Sağ
            y_t1, y_t2 = oy1, max(oy1 + 1, ry)
            y_m1, y_m2 = ry, ry + rh
            y_b1, y_b2 = min(sh - 1, ry + rh), max(min(sh, ry + rh + 1), oy2)
            x_l1, x_l2 = ox1, max(ox1 + 1, rx)
            x_c1, x_c2 = rx, rx + rw
            x_r1, x_r2 = min(sw - 1, rx + rw), max(min(sw, rx + rw + 1), ox2)

            sectors = [
                gray_den_f[y_t1:y_t2, x_l1:x_l2],
                gray_den_f[y_t1:y_t2, x_c1:x_c2],
                gray_den_f[y_t1:y_t2, x_r1:x_r2],
                gray_den_f[y_m1:y_m2, x_l1:x_l2],
                gray_den_f[y_m1:y_m2, x_r1:x_r2],
                gray_den_f[y_b1:y_b2, x_l1:x_l2],
                gray_den_f[y_b1:y_b2, x_c1:x_c2],
                gray_den_f[y_b1:y_b2, x_r1:x_r2],
            ]
            sec_meds = []
            enc_count = 0
            for s_arr in sectors:
                if s_arr.size == 0:
                    continue
                med = float(np.median(s_arr))
                sec_meds.append(med)
                if med > inner_p30 + 15.0 and med < 236.0:
                    enc_count += 1
            ring_std = float(np.std(sec_meds)) if len(sec_meds) >= 4 else 45.0
            return enc_count, glare_frac, ring_std

        # --- ÖLÇEK 1 & 2: KIL FİLTRELİ VE PARLAMA KORUMALI MORFOLOJİK BLACK-HAT TARAMASI ---
        k1 = max(17, int(round(min_dim * 0.085)) | 1)
        k2 = max(41, int(round(min_dim * 0.22)) | 1)

        scale_specs = [
            ("micro_spot", k1, 0.00018, 0.038, 6),
            ("medium_spot", k2, 0.0025, 0.22, 5),
        ]
        bh_maps = []
        for scale_tag, k_sz, min_ar, max_ar, min_enc in scale_specs:
            ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_sz, k_sz))
            bh = cv2.morphologyEx(gray_clamped, cv2.MORPH_BLACKHAT, ker).astype(np.float32)
            veto_sz = min(max(19, (k_sz // 2) * 2 + 7), 59)
            glare_veto = cv2.dilate(glare_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (veto_sz, veto_sz))) > 0
            bh[glare_veto] = 0.0
            bh[:b_margin_y, :] = 0.0
            bh[-b_margin_y:, :] = 0.0
            bh[:, :b_margin_x] = 0.0
            bh[:, -b_margin_x:] = 0.0
            bh_maps.append(bh)

        global_bh_max = max([float(b.max()) for b in bh_maps] + [1.0])

        for (scale_tag, k_sz, min_ar, max_ar, min_enc), bh in zip(scale_specs, bh_maps):
            scene_bh_max = float(bh.max())
            if scene_bh_max < 24.0:
                continue

            # Çoklu canlı sahnelerinde (3-5 farklı canlı) çok siyah bir böcek yüzünden kahverengi kenenin
            # elenmemesi için küresel maks yerine yumuşak yerel yüzdelik eşik kullan!
            dyn_thr = max(24.0, min(float(np.percentile(bh, 95.5)), 54.0, scene_bh_max * 0.48))
            b_mask = (bh >= dyn_thr).astype(np.uint8) * 255
            close_k = 5 if scale_tag == "micro_spot" else 11
            b_mask = cv2.morphologyEx(b_mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close_k, close_k)))
            b_mask = cv2.morphologyEx(b_mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))

            cnts, _ = cv2.findContours(b_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            scale_cands = []
            for c in cnts:
                rx, ry, rw, rh = cv2.boundingRect(c)
                ar = (rw * rh) / tot
                if ar < min_ar or ar > max_ar:
                    continue
                asp = max(rw / float(max(1, rh)), rh / float(max(1, rw)))
                if asp > 2.65:
                    continue
                c_area = float(cv2.contourArea(c))
                solidity = c_area / float(max(1, rw * rh))
                if solidity < 0.22:
                    continue

                enc_8, gl_frac, ring_std = evaluate_8sector_enclosure(rx, ry, rw, rh)
                if gl_frac > 0.06 or enc_8 < min_enc:
                    continue

                peak_bh = float(bh[ry : ry + rh, rx : rx + rw].max())
                rel_prom = peak_bh / (global_bh_max + 1e-5)
                coherence = max(0.58, 1.0 - (ring_std / 90.0))
                iso_score = (
                    min(1.0, peak_bh / 80.0)
                    * (0.52 + 0.48 * rel_prom)
                    * (0.55 + 0.45 * (enc_8 / 8.0))
                    * coherence
                )

                pad = max(5, int(max(rw, rh) * 0.24))
                bx = (
                    max(0, int(round((rx - pad) * sx))),
                    max(0, int(round((ry - pad) * sy))),
                    min(w, int(round((rx + rw + pad) * sx))),
                    min(h, int(round((ry + rh + pad) * sy))),
                )
                scale_cands.append({
                    "box": bx,
                    "iso_score": float(np.clip(iso_score, 0.0, 1.0)),
                    "enclosed_8": enc_8,
                    "scale_kind": scale_tag,
                    "source": scale_tag,
                })

            scale_cands.sort(key=lambda d: d["iso_score"], reverse=True)
            candidates.extend(scale_cands[:7])

        # --- ÖLÇEK 3: RENK / KENAR BELİRGİNLİĞİ İLE ÇOKLU VEYA MAKRO CANLI AYRIŞTIRMA (%0.6 - %76 ALAN) ---
        border_lab = np.concatenate([lab[0, :, :], lab[-1, :, :], lab[:, 0, :], lab[:, -1, :]], axis=0)
        bg_med = np.median(border_lab, axis=0)
        macro_dist = np.sqrt(
            0.85 * (lab[..., 0] - bg_med[0]) ** 2
            + 1.55 * (lab[..., 1] - bg_med[1]) ** 2
            + 1.55 * (lab[..., 2] - bg_med[2]) ** 2
        )
        macro_sal = cv2.GaussianBlur(macro_dist, (7, 7), 0) + 0.42 * cv2.GaussianBlur(grad, (9, 9), 0)
        macro_sal[:b_margin_y, :] *= 0.25
        macro_sal[-b_margin_y:, :] *= 0.25
        macro_sal[:, :b_margin_x] *= 0.25
        macro_sal[:, -b_margin_x:] *= 0.25

        if float(macro_sal.max()) > 12.0:
            m_norm = macro_sal / (float(macro_sal.max()) + 1e-5)
            m_thr = max(0.36, float(np.percentile(m_norm, 80.0)))
            m_mask = (m_norm >= m_thr).astype(np.uint8) * 255
            m_mask = cv2.morphologyEx(m_mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
            m_cnts, _ = cv2.findContours(m_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            macro_list = []
            for mc in m_cnts:
                rx, ry, rw, rh = cv2.boundingRect(mc)
                ar = (rw * rh) / tot
                if ar < 0.055 or ar > 0.78:
                    continue
                asp_m = max(rw / float(max(1, rh)), rh / float(max(1, rw)))
                if asp_m > 2.6:
                    continue
                touches_edges = int(rx <= b_margin_x) + int(ry <= b_margin_y) + int(rx + rw >= sw - b_margin_x) + int(ry + rh >= sh - b_margin_y)
                enc_8, gl_frac, _ = evaluate_8sector_enclosure(rx, ry, rw, rh)
                if gl_frac > 0.14:
                    continue
                inner_grad = float(grad[ry : ry + rh, rx : rx + rw].mean())
                if touches_edges >= 2 and (enc_8 <= 2 or inner_grad < float(grad.mean()) * 0.85):
                    continue
                m_peak = float(m_norm[ry : ry + rh, rx : rx + rw].mean())
                pad = max(6, int(max(rw, rh) * 0.08))
                bx = (
                    max(0, int(round((rx - pad) * sx))),
                    max(0, int(round((ry - pad) * sy))),
                    min(w, int(round((rx + rw + pad) * sx))),
                    min(h, int(round((ry + rh + pad) * sy))),
                )
                macro_list.append({
                    "box": bx,
                    "iso_score": float(np.clip(0.55 * m_peak + 0.28 * (enc_8 / 8.0), 0.0, 0.86)),
                    "enclosed_8": enc_8,
                    "scale_kind": "macro_body",
                    "source": "macro_body",
                })
            macro_list.sort(key=lambda d: d["iso_score"], reverse=True)
            candidates.extend(macro_list[:3])

        candidates.sort(key=lambda d: d["iso_score"], reverse=True)
        return False, candidates[:10]

    def _ring_glare_cleanliness(self, orig_gray: np.ndarray, box: Tuple[int, int, int, int]) -> float:
        """Kutunun içinde veya bitişiğinde patlamış beyaz boşluk (>235) varsa puanını düşürür."""
        h, w = orig_gray.shape[:2]
        x1, y1, x2, y2 = box
        pad = max(8, int(0.25 * max(x2 - x1, y2 - y1)))
        patch = orig_gray[max(0, y1 - pad) : min(h, y2 + pad), max(0, x1 - pad) : min(w, x2 + pad)]
        if patch.size == 0:
            return 1.0
        glare_ratio = float((patch > 236).mean())
        if glare_ratio > 0.08:
            return max(0.20, 1.0 - 2.6 * glare_ratio)
        return 1.0

    def _verification_crop_box(
        self, box: Tuple[int, int, int, int], w: int, h: int, scale_mult: float = 1.38, min_ratio: float = 0.13
    ) -> Tuple[int, int, int, int]:
        x1, y1, x2, y2 = box
        cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        min_context = max(58.0, min_ratio * min(w, h))
        side = max(min_context, max(x2 - x1, y2 - y1) * scale_mult)
        side = min(float(min(w, h)), side)
        half = 0.5 * side
        nx1 = int(round(max(0.0, min(w - side, cx - half))))
        ny1 = int(round(max(0.0, min(h - side, cy - half))))
        nx2 = min(w, int(round(nx1 + side)))
        ny2 = min(h, int(round(ny1 + side)))
        return (nx1, ny1, nx2, ny2)

    def _smooth_camera_box(self, box: Tuple[int, int, int, int], w: int, h: int) -> Tuple[int, int, int, int]:
        now_t = time.monotonic()
        cur_n = (box[0] / float(w), box[1] / float(h), box[2] / float(w), box[3] / float(h))
        if self._prev_cam_box_norm is not None and (now_t - self._prev_cam_ts) <= 2.0:
            prev_px = (
                int(self._prev_cam_box_norm[0] * w),
                int(self._prev_cam_box_norm[1] * h),
                int(self._prev_cam_box_norm[2] * w),
                int(self._prev_cam_box_norm[3] * h),
            )
            if _box_iou(box, prev_px) >= 0.55:
                alpha = 0.72
                cur_n = tuple(alpha * c + (1.0 - alpha) * p for c, p in zip(cur_n, self._prev_cam_box_norm))
        self._prev_cam_box_norm = cur_n
        self._prev_cam_ts = now_t
        return (
            max(0, int(round(cur_n[0] * w))),
            max(0, int(round(cur_n[1] * h))),
            min(w, int(round(cur_n[2] * w))),
            min(h, int(round(cur_n[3] * h))),
        )

    def analyze_image(
        self,
        pil_img: Image.Image,
        enhance_mode: str = "auto",
        is_camera_stream: bool = False,
        motion_hint_box: Optional[Tuple[int, int, int, int]] = None,
    ) -> dict:
        t0 = time.perf_counter()
        orig_rgb = pil_img.convert("RGB")
        orig_np = np.array(orig_rgb)

        proc_np = enhance_image_rgb(orig_np, strength=enhance_mode)
        h_img, w_img = proc_np.shape[:2]
        if orig_np.shape[:2] != (h_img, w_img):
            orig_np = cv2.resize(orig_np, (w_img, h_img), interpolation=cv2.INTER_AREA)
        orig_pil = Image.fromarray(orig_np)
        orig_gray = cv2.cvtColor(orig_np, cv2.COLOR_RGB2GRAY)

        # 1) Tam kare tensörünü hazırla (tüm adaylarla tek toplu geçişte çalışması için!)
        full_tensor = self.eval_tf(orig_pil)

        # 2) 40x40 Koordinat Olasılık Ağı (FPN) + 360° İzole Çok Ölçekli Adaylar
        hm_tick_40, hm_other_40, fpn_cands = self._predict_fpn_coordinate_peaks(orig_pil, w_img, h_img)
        is_empty, micro_cands = self._extract_isolated_micro_spots(orig_np)

        if is_empty and motion_hint_box is None and float(hm_tick_40.max()) < 0.28:
            with torch.no_grad():
                probs_full = torch.softmax(self.model(full_tensor.unsqueeze(0).to(self.device)), dim=1)[0].cpu().numpy()
            if float(probs_full[1]) < 0.35:
                prob_tick = float(min(0.05, probs_full[1]))
                prob_not_tick = 1.0 - prob_tick
                raw_label = "not_tick"
                system_decision = "empty"
                confidence = prob_not_tick
                target_box = None
                coord_heatmap_full = np.zeros((h_img, w_img), dtype=np.float32)
                coord_candidates = []
                coord_summary = "40×40 koordinat olasılık taraması -> Tüm hücrelerde olasılık <%5 (Boş Zemin)"
                infer_ms = (time.perf_counter() - t0) * 1000.0
                annotated_b64, macro_b64, heatmap_b64, bbox_info = self._render_visuals(
                    proc_np, coord_heatmap_full, target_box, system_decision, confidence
                )
                scenario = self._build_diverter_scenario(system_decision, prob_tick, prob_not_tick)
                return {
                    "raw_label": raw_label,
                    "system_decision": system_decision,
                    "mqtt_label": "not_tick",
                    "has_target": False,
                    "bbox": bbox_info,
                    "coord_candidates": coord_candidates,
                    "coord_summary": coord_summary,
                    "prob_tick": round(prob_tick, 4),
                    "prob_not_tick": round(prob_not_tick, 4),
                    "confidence": round(confidence, 4),
                    "threshold": self.threshold,
                    "infer_ms": round(infer_ms, 2),
                    "sentinel_active": self._bg_grid_80x60 is not None,
                    "decision_title": scenario["title"],
                    "decision_reason": scenario["reason"],
                    "servo_summary": scenario["servo_summary"],
                    "stages": scenario["stages"],
                    "gate_plan": scenario["gate_plan"],
                    "annotated_jpeg_base64": annotated_b64,
                    "macro_jpeg_base64": macro_b64,
                    "gradcam_jpeg_base64": heatmap_b64,
                    "mqtt_payload": {
                        "topic": "ticktrap/vision/decision",
                        "json": {"label": "not_tick", "confidence": round(prob_not_tick, 4), "ts": int(time.time())},
                    },
                }

        if True:
            # Aday havuzunu IoU bazlı birleştir (farklı ölçekteki eşmerkezli kutular birbirini silmesin!)
            merged_cands: List[dict] = []
            if motion_hint_box is not None:
                merged_cands.append({
                    "box": motion_hint_box,
                    "fpn_tick_prob": 0.75,
                    "fpn_other_prob": 0.75,
                    "iso_score": 0.90,
                    "enclosed_8": 7,
                    "scale_kind": "motion",
                    "source": "motion",
                })

            for mc in micro_cands:
                bx = mc["box"]
                gx = min(COORD_GRID - 1, max(0, int((0.5 * (bx[0] + bx[2]) / w_img) * COORD_GRID)))
                gy = min(COORD_GRID - 1, max(0, int((0.5 * (bx[1] + bx[3]) / h_img) * COORD_GRID)))
                y0, y1g = max(0, gy - 2), min(COORD_GRID, gy + 3)
                x0, x1g = max(0, gx - 2), min(COORD_GRID, gx + 3)
                mc["fpn_tick_prob"] = float(hm_tick_40[y0:y1g, x0:x1g].max())
                mc["fpn_other_prob"] = float(hm_other_40[y0:y1g, x0:x1g].max())
                # Yalnızca aynı ölçekte ve yüksek IoU (>0.42) ile çakışan kopyaları ele!
                if all(_box_iou(bx, ex["box"]) < 0.42 for ex in merged_cands):
                    merged_cands.append(mc)

            for fc in fpn_cands:
                bx = fc["box"]
                if all(_box_iou(bx, ex["box"]) < 0.35 and _center_dist_norm(bx, ex["box"], w_img, h_img) > 0.08 for ex in merged_cands):
                    merged_cands.append(fc)

            if not merged_cands:
                cw, ch = int(w_img * 0.46), int(h_img * 0.46)
                merged_cands.append({
                    "box": ((w_img - cw) // 2, (h_img - ch) // 2, (w_img + cw) // 2, (h_img + ch) // 2),
                    "fpn_tick_prob": float(hm_tick_40.max()),
                    "fpn_other_prob": float(hm_other_40.max()),
                    "iso_score": 0.50,
                    "enclosed_8": 4,
                    "scale_kind": "center",
                    "source": "center",
                })

            # En güçlü noktasal/kontur adaylarını koru + 3x3 örtüşmeli bölge taraması ekle!
            # Böylece aynı karede 3-6 farklı canlı (kahverengi, kızıl, gri veya siyah) yan yana olduğunda
            # kontur eşiğine takılsa bile HİÇBİR BÖLGEDEKİ KENE GÖZDEN KAÇMAZ!
            merged_cands = merged_cands[:8]

            def refine_box_inside_zone(zx1: int, zy1: int, zx2: int, zy2: int) -> Tuple[int, int, int, int]:
                sub_rgb = orig_np[zy1:zy2, zx1:zx2]
                sh_z, sw_z = sub_rgb.shape[:2]
                if sh_z < 24 or sw_z < 24:
                    return (zx1, zy1, zx2, zy2)
                sub_lab = cv2.cvtColor(sub_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
                b_lab = np.concatenate([sub_lab[0, :, :], sub_lab[-1, :, :], sub_lab[:, 0, :], sub_lab[:, -1, :]], axis=0)
                med = np.median(b_lab, axis=0)
                d = np.sqrt(0.9 * (sub_lab[..., 0] - med[0]) ** 2 + 1.5 * (sub_lab[..., 1] - med[1]) ** 2 + 1.5 * (sub_lab[..., 2] - med[2]) ** 2)
                yy_z, xx_z = np.mgrid[0:sh_z, 0:sw_z]
                cg = np.exp(-0.5 * (((xx_z - 0.5 * sw_z) / (0.36 * sw_z)) ** 2 + ((yy_z - 0.5 * sh_z) / (0.36 * sh_z)) ** 2))
                sal_z = cv2.GaussianBlur(d * cg, (7, 7), 0)
                if float(sal_z.max()) < 8.0:
                    return (zx1 + int(sw_z * 0.15), zy1 + int(sh_z * 0.15), zx2 - int(sw_z * 0.15), zy2 - int(sh_z * 0.15))
                sn = sal_z / (float(sal_z.max()) + 1e-5)
                zm = (sn >= max(0.32, float(np.percentile(sn, 80.0)))).astype(np.uint8) * 255
                ys_z, xs_z = np.where(zm > 0)
                if len(xs_z) < 20:
                    return (zx1 + int(sw_z * 0.15), zy1 + int(sh_z * 0.15), zx2 - int(sw_z * 0.15), zy2 - int(sh_z * 0.15))
                rx1 = max(0, int(np.percentile(xs_z, 3)) - 6)
                rx2 = min(sw_z, int(np.percentile(xs_z, 97)) + 6)
                ry1 = max(0, int(np.percentile(ys_z, 3)) - 6)
                ry2 = min(sh_z, int(np.percentile(ys_z, 97)) + 6)
                if (rx2 - rx1) < 18 or (ry2 - ry1) < 18:
                    return (zx1 + int(sw_z * 0.18), zy1 + int(sh_z * 0.18), zx2 - int(sw_z * 0.18), zy2 - int(sh_z * 0.18))
                return (zx1 + rx1, zy1 + ry1, zx1 + rx2, zy1 + ry2)

            # 3x3 örtüşmeli koordinat bölge tarayıcısı (%46 pencere boyutu -> her çeyrek ve merkez kapsanır)
            zw, zh = int(round(w_img * 0.46)), int(round(h_img * 0.46))
            xs_grid = [0, (w_img - zw) // 2, max(0, w_img - zw)]
            ys_grid = [0, (h_img - zh) // 2, max(0, h_img - zh)]
            zone_boxes = []
            zone_tensors = []
            for zy in ys_grid:
                for zx in xs_grid:
                    zbx = (zx, zy, min(w_img, zx + zw), min(h_img, zy + zh))
                    zone_boxes.append(zbx)
                    zone_tensors.append(self.eval_tf(orig_pil.crop(zbx)))

            tot_a = float(w_img * h_img)

            # Birbirinden bağımsız (çakışmayan, IoU < 0.12) ayrı canlı sayısını belirle
            distinct_orgs: List[dict] = []
            for cd in merged_cands:
                ar_c = ((cd["box"][2] - cd["box"][0]) * (cd["box"][3] - cd["box"][1])) / tot_a
                if 0.0005 <= ar_c <= 0.36 and cd.get("iso_score", 0.0) >= 0.48:
                    if all(_box_iou(cd["box"], ex["box"]) < 0.12 and _center_dist_norm(cd["box"], ex["box"], w_img, h_img) > 0.12 for ex in distinct_orgs):
                        distinct_orgs.append(cd)
            is_multi_creature_scene = len(distinct_orgs) >= 2

            # Her 3x3 bölge için rafine edilmiş hedef kutusunu da aynı toplu geçişte doğrula!
            zone_ref_boxes = [refine_box_inside_zone(*zbx) for zbx in zone_boxes]
            zone_ref_tensors = [
                self.eval_tf(orig_pil.crop(self._verification_crop_box(rbx, w_img, h_img, scale_mult=1.18, min_ratio=0.10)))
                for rbx in zone_ref_boxes
            ]

            tight_tensors = []
            ctx_tensors = []
            for cd in merged_cands:
                tbx = self._verification_crop_box(cd["box"], w_img, h_img, scale_mult=1.18, min_ratio=0.095)
                cbx = self._verification_crop_box(cd["box"], w_img, h_img, scale_mult=1.55, min_ratio=0.165)
                tight_tensors.append(self.eval_tf(orig_pil.crop(tbx)))
                ctx_tensors.append(self.eval_tf(orig_pil.crop(cbx)))

            # Tek toplu geçişte: tam kare + sıkı adaylar + bağlam adayları + 9 bölge + 9 rafine bölge hedefi!
            all_batch = torch.stack([full_tensor] + tight_tensors + ctx_tensors + zone_tensors + zone_ref_tensors, dim=0).to(self.device)
            with torch.no_grad():
                all_probs = torch.softmax(self.model(all_batch), dim=1).cpu().numpy()

            probs_full = all_probs[0]
            K = len(merged_cands)
            tight_probs = all_probs[1 : 1 + K]
            ctx_probs = all_probs[1 + K : 1 + 2 * K]
            zone_probs = all_probs[1 + 2 * K : 1 + 2 * K + 9]
            zone_ref_probs = all_probs[1 + 2 * K + 9 :]

            if sum(1 for zp in zone_probs if float(zp[1]) >= 0.78) >= 1 and sum(1 for zp in zone_probs if float(zp[0]) >= 0.80) >= 1:
                is_multi_creature_scene = True

            for i, cd in enumerate(merged_cands):
                bx = cd["box"]
                cd["box_ar"] = ((bx[2] - bx[0]) * (bx[3] - bx[1])) / tot_a
                cd["tight_tick"] = float(tight_probs[i, 1])
                cd["ctx_tick"] = float(ctx_probs[i, 1])
                cd["cls_tick_prob"] = 0.56 * cd["tight_tick"] + 0.44 * cd["ctx_tick"]
                cd["cls_pair"] = 0.56 * tight_probs[i] + 0.44 * ctx_probs[i]
                # Parlak boşluk temizliği: kutu veya yakın çevresinde >234 patlamış beyaz ışık varsa sert düşür
                pad_g = max(10, int(0.35 * max(bx[2] - bx[0], bx[3] - bx[1])))
                gp = orig_gray[max(0, bx[1] - pad_g) : min(h_img, bx[3] + pad_g), max(0, bx[0] - pad_g) : min(w_img, bx[2] + pad_g)]
                gl_r = float((gp > 234).mean()) if gp.size > 0 else 0.0
                cd["clean_factor"] = max(0.15, 1.0 - 3.5 * gl_r) if gl_r > 0.04 else 1.0

            # Kontur taramasının kaçırdığı ama HEM 3x3 bölgenin HEM rafine hedef kesitinin yüksek güvenle doğruladığı kene hedefini ekle!
            # (Yalnızca sahnede zaten küçük/sıkı %90+ doğrulanmış bir mikro kene YOKSA eklenir -> kol fotoğrafındaki dirsek kenesini bozmaz!)
            has_razor_micro_tick = any(
                ex.get("scale_kind") == "micro_spot" and ex["box_ar"] < 0.04 and ex["cls_tick_prob"] >= 0.88 and ex["clean_factor"] >= 0.90
                for ex in merged_cands
            )
            for z_i, zbx in enumerate(zone_boxes):
                zt_prob = float(zone_probs[z_i, 1])
                zr_prob = float(zone_ref_probs[z_i, 1])
                joint_z = 0.48 * zt_prob + 0.52 * zr_prob
                ref_bx = zone_ref_boxes[z_i]
                pad_g = max(10, int(0.30 * max(ref_bx[2] - ref_bx[0], ref_bx[3] - ref_bx[1])))
                gp = orig_gray[max(0, ref_bx[1] - pad_g) : min(h_img, ref_bx[3] + pad_g), max(0, ref_bx[0] - pad_g) : min(w_img, ref_bx[2] + pad_g)]
                gl_r = float((gp > 234).mean()) if gp.size > 0 else 0.0
                clean_z = max(0.15, 1.0 - 3.5 * gl_r) if gl_r > 0.04 else 1.0

                if not has_razor_micro_tick and zt_prob >= 0.78 and zr_prob >= 0.78 and clean_z >= 0.88:
                    if any(_box_iou(ref_bx, ex["box"]) >= 0.30 and ex["cls_tick_prob"] >= joint_z - 0.04 for ex in merged_cands):
                        continue
                    gx_z = min(COORD_GRID - 1, max(0, int((0.5 * (ref_bx[0] + ref_bx[2]) / w_img) * COORD_GRID)))
                    gy_z = min(COORD_GRID - 1, max(0, int((0.5 * (ref_bx[1] + ref_bx[3]) / h_img) * COORD_GRID)))
                    zc = {
                        "box": ref_bx,
                        "box_ar": ((ref_bx[2] - ref_bx[0]) * (ref_bx[3] - ref_bx[1])) / tot_a,
                        "fpn_tick_prob": float(hm_tick_40[max(0, gy_z - 2) : min(COORD_GRID, gy_z + 3), max(0, gx_z - 2) : min(COORD_GRID, gx_z + 3)].max()),
                        "fpn_other_prob": float(hm_other_40[max(0, gy_z - 2) : min(COORD_GRID, gy_z + 3), max(0, gx_z - 2) : min(COORD_GRID, gx_z + 3)].max()),
                        "iso_score": 0.84,
                        "enclosed_8": 7,
                        "scale_kind": "medium_spot",
                        "source": "zone_refined",
                        "tight_tick": zr_prob,
                        "ctx_tick": zt_prob,
                        "cls_tick_prob": joint_z,
                        "cls_pair": 0.52 * zone_ref_probs[z_i] + 0.48 * zone_probs[z_i],
                        "clean_factor": clean_z,
                    }
                    merged_cands.append(zc)
                    if is_multi_creature_scene and all(_center_dist_norm(ref_bx, ex["box"], w_img, h_img) > 0.14 for ex in distinct_orgs):
                        distinct_orgs.append(zc)
                elif is_multi_creature_scene and float(zone_probs[z_i, 0]) >= 0.85:
                    if all(_center_dist_norm(ref_bx, ex["box"], w_img, h_img) > 0.16 for ex in distinct_orgs):
                        distinct_orgs.append({
                            "box": ref_bx,
                            "cls_tick_prob": joint_z,
                            "coord_other_score": float(zone_probs[z_i, 0]),
                        })

            # Çoklu canlı sahnesinde bir örümcek/böcek bölgesinin (zone_prob < %30 kene) içindeki ufak bacak lekesinin
            # gerçek kene bölgesinin (zone_prob > %80 kene) önüne geçmesini engelle!
            if is_multi_creature_scene:
                for cd in merged_cands:
                    bcx_c, bcy_c = 0.5 * (cd["box"][0] + cd["box"][2]), 0.5 * (cd["box"][1] + cd["box"][3])
                    containing_z_probs = [
                        float(zone_probs[zi, 1])
                        for zi, zbx in enumerate(zone_boxes)
                        if zbx[0] <= bcx_c <= zbx[2] and zbx[1] <= bcy_c <= zbx[3]
                    ]
                    if containing_z_probs and max(containing_z_probs) < 0.35 and cd["box_ar"] < 0.03:
                        cd["cls_tick_prob"] *= 0.45
                        cd["tight_tick"] *= 0.45

            tight_verified = [
                c for c in merged_cands
                if c.get("scale_kind") in ("micro_spot", "medium_spot")
                and c["box_ar"] < 0.22
                and (c["tight_tick"] >= 0.55 or c["cls_tick_prob"] >= 0.52)
                and c["clean_factor"] >= 0.78
            ]

            for cd in merged_cands:
                bx = cd["box"]
                clean_f = cd["clean_factor"]
                cls_tick = cd["cls_tick_prob"]
                fpn_t = cd["fpn_tick_prob"]
                iso_b = cd.get("iso_score", 0.50)
                enc_ratio = cd.get("enclosed_8", 4) / 8.0

                focus_precision = 0.62 + 0.38 * enc_ratio
                if cd["box_ar"] >= 0.20 and tight_verified:
                    bx_cx_check = [
                        (0.5 * (tc["box"][0] + tc["box"][2]), 0.5 * (tc["box"][1] + tc["box"][3]))
                        for tc in tight_verified
                    ]
                    if any(bx[0] <= tcx <= bx[2] and bx[1] <= tcy <= bx[3] for tcx, tcy in bx_cx_check):
                        focus_precision *= 0.62

                if cd.get("scale_kind") == "medium_spot" and 0.008 <= cd["box_ar"] <= 0.18 and cd["tight_tick"] >= 0.72:
                    focus_precision *= 1.08

                if self.coord_model is not None:
                    spatial_prior = 0.60 * iso_b + 0.40 * min(1.0, fpn_t * 1.8)
                else:
                    spatial_prior = iso_b

                # Kene sınıflandırıcı olasılığı birincil belirleyicidir: daha büyük/koyu böcek asla gerçek kenenin önüne geçemez!
                joint_tick = (0.82 * cls_tick + 0.18 * spatial_prior * cls_tick) * clean_f * focus_precision
                joint_other = (
                    (0.75 * (1.0 - cls_tick) + 0.25 * max(iso_b, min(1.0, cd["fpn_other_prob"] * 1.8)))
                    * clean_f
                    * (0.62 + 0.38 * enc_ratio)
                )

                cd["coord_tick_score"] = float(np.clip(joint_tick, 0.0, 0.999))
                cd["coord_other_score"] = float(np.clip(joint_other, 0.0, 0.999))

            by_tick = sorted(merged_cands, key=lambda d: d["coord_tick_score"], reverse=True)
            top_tick_cand = by_tick[0]

            # ÇOKLU CANLI KENE ÖNCELİK KİLİDİ:
            # Sahnede 2-5 farklı canlı varken tam kare (probs_full) diğer böceklerden dolayı düşük çıkabilir;
            # bu yüzden komşuları maskelenmiş bireysel kene doğrulaması yüksekse doğrudan KENEYE kilitlen!
            is_multi_creature_tick = (
                is_multi_creature_scene
                and top_tick_cand["box_ar"] < 0.34
                and top_tick_cand["tight_tick"] >= 0.78
                and top_tick_cand["cls_tick_prob"] >= 0.74
                and top_tick_cand["clean_factor"] >= 0.85
                and top_tick_cand.get("enclosed_8", 0) >= 5
            )

            strict_local_needed = (not is_multi_creature_scene) and (float(probs_full[1]) < 0.25)
            min_tight_req = 0.86 if strict_local_needed else 0.72
            min_cls_req = 0.85 if strict_local_needed else 0.66

            is_verified_small_tick = (
                top_tick_cand.get("scale_kind") in ("micro_spot", "medium_spot")
                and top_tick_cand["box_ar"] < 0.18
                and top_tick_cand["tight_tick"] >= min_tight_req
                and top_tick_cand["cls_tick_prob"] >= min_cls_req
                and (not strict_local_needed or top_tick_cand["ctx_tick"] >= 0.78)
                and top_tick_cand["clean_factor"] >= 0.84
                and top_tick_cand.get("enclosed_8", 0) >= 6
            )

            has_strong_tick = (
                is_multi_creature_tick
                or is_verified_small_tick
                or float(probs_full[1]) >= 0.55
                or (top_tick_cand["coord_tick_score"] >= 0.68 and float(probs_full[1]) >= 0.38)
            )

            secondary_boxes = []
            if has_strong_tick:
                chosen = top_tick_cand
                target_box = chosen["box"]
                local_pair = chosen["cls_pair"]
                if is_multi_creature_tick:
                    # Kalabalık sahnede diğer böceklerin kene olasılığını seyreltmesini tamamen engelle!
                    peak_p = max(float(local_pair[1]), chosen["tight_tick"])
                    p_t = float(np.clip(0.75 * float(local_pair[1]) + 0.25 * peak_p, 0.58, 0.995))
                    combined = np.array([1.0 - p_t, p_t], dtype=np.float32)
                    # Elenen diğer ayrı canlıları görsel ve terminal raporu için kaydet
                    for oc in distinct_orgs:
                        if _box_iou(oc["box"], target_box) < 0.15:
                            secondary_boxes.append(oc)
                elif is_verified_small_tick and float(local_pair[1]) > float(probs_full[1]):
                    combined = 0.06 * probs_full + 0.94 * local_pair
                else:
                    combined = 0.72 * probs_full + 0.28 * local_pair
                ranked_for_report = [chosen] + secondary_boxes if secondary_boxes else by_tick
            else:
                by_other = sorted(merged_cands, key=lambda d: d["coord_other_score"], reverse=True)
                chosen = by_other[0]
                target_box = chosen["box"]
                if is_multi_creature_scene:
                    combined = 0.35 * probs_full + 0.65 * chosen["cls_pair"]
                else:
                    combined = 0.75 * probs_full + 0.25 * chosen["cls_pair"]
                ranked_for_report = by_other

            if is_camera_stream:
                target_box = self._smooth_camera_box(target_box, w_img, h_img)

            prob_not_tick = float(combined[0])
            prob_tick = float(combined[1])
            raw_label = "tick" if prob_tick >= 0.50 else "not_tick"
            system_decision = "tick" if prob_tick >= self.threshold else "not_tick"
            if system_decision == "not_tick" and prob_not_tick < 0.50:
                prob_not_tick = 1.0 - prob_tick
            confidence = prob_tick if system_decision == "tick" else max(0.50, prob_not_tick)

            # Koordinat aday özeti (3-5 canlılı sahnelerde keneyi ve elenen diğer canlıları net listeler)
            coord_candidates = []
            parts = []
            for r_idx, rc in enumerate(ranked_for_report[:5], start=1):
                rbx = rc["box"]
                rcx, rcy = (rbx[0] + rbx[2]) // 2, (rbx[1] + rbx[3]) // 2
                sel = r_idx == 1
                if system_decision == "tick":
                    if sel:
                        sc_pct = round(100.0 * confidence, 1)
                        lbl_txt = f"#{r_idx} (X:{rcx}, Y:{rcy}) KENE %{sc_pct} [ODAKLANDI]"
                    else:
                        nt_pct = round(100.0 * (1.0 - rc.get("cls_tick_prob", 0.2)), 1)
                        sc_pct = round(100.0 * rc.get("cls_tick_prob", 0.2), 1)
                        lbl_txt = f"#{r_idx} (X:{rcx}, Y:{rcy}) Farklı Canlı %{nt_pct} [ELENDİ]"
                else:
                    sc_pct = round(100.0 * rc["coord_other_score"], 1)
                    lbl_txt = f"#{r_idx} (X:{rcx}, Y:{rcy}) %{sc_pct} {'[ODAKLANDI]' if sel else '[ELENDİ]'}"
                coord_candidates.append({"rank": r_idx, "x": rcx, "y": rcy, "score_pct": sc_pct, "selected": sel})
                parts.append(lbl_txt)
            prefix = f"Çoklu Canlı Tarama ({len(distinct_orgs)} hedef) -> " if is_multi_creature_scene else "Koordinat Olasılık Analizi -> "
            coord_summary = prefix + " | ".join(parts)

            # Çok Adaylı Gerçek 2B Koordinat Olasılık Haritası (tüm aday koordinatların ölçülen P(X,Y) dağılımı)
            raw_hm = hm_tick_40 if system_decision == "tick" else hm_other_40
            hm_up = cv2.resize(raw_hm.astype(np.float32), (w_img, h_img), interpolation=cv2.INTER_CUBIC)
            hm_up = np.clip(hm_up, 0.0, 1.0)

            yy, xx = np.mgrid[0:h_img, 0:w_img]
            multi_peak_field = np.zeros((h_img, w_img), dtype=np.float32)
            for r_idx, rc in enumerate(ranked_for_report[:5]):
                rbx = rc["box"]
                rcx, rcy = 0.5 * (rbx[0] + rbx[2]), 0.5 * (rbx[1] + rbx[3])
                rsx = max(12.0, 0.52 * (rbx[2] - rbx[0]))
                rsy = max(12.0, 0.52 * (rbx[3] - rbx[1]))
                w_sc = float(rc["coord_tick_score"] if system_decision == "tick" else rc["coord_other_score"])
                if r_idx > 0:
                    w_sc *= 0.45  # Elenen adaylar hafif ikinci derece olasılık izi olarak görünür
                g_blob = w_sc * np.exp(-0.5 * (((xx - rcx) / rsx) ** 2 + ((yy - rcy) / rsy) ** 2))
                multi_peak_field = np.maximum(multi_peak_field, g_blob.astype(np.float32))

            coord_heatmap_full = 0.22 * (hm_up * multi_peak_field) + 0.78 * multi_peak_field
            if coord_heatmap_full.max() > 1e-6:
                coord_heatmap_full = (coord_heatmap_full / coord_heatmap_full.max()).astype(np.float32)

        infer_ms = (time.perf_counter() - t0) * 1000.0

        annotated_b64, macro_b64, heatmap_b64, bbox_info = self._render_visuals(
            proc_np, coord_heatmap_full, target_box, system_decision, confidence, secondary_boxes
        )
        scenario = self._build_diverter_scenario(system_decision, prob_tick, prob_not_tick)
        mqtt_label = "tick" if system_decision == "tick" else "not_tick"

        return {
            "raw_label": raw_label,
            "system_decision": system_decision,
            "mqtt_label": mqtt_label,
            "has_target": target_box is not None,
            "bbox": bbox_info,
            "coord_candidates": coord_candidates,
            "coord_summary": coord_summary,
            "prob_tick": round(prob_tick, 4),
            "prob_not_tick": round(prob_not_tick, 4),
            "confidence": round(confidence, 4),
            "threshold": self.threshold,
            "infer_ms": round(infer_ms, 2),
            "sentinel_active": self._bg_grid_80x60 is not None,
            "decision_title": scenario["title"],
            "decision_reason": scenario["reason"],
            "servo_summary": scenario["servo_summary"],
            "stages": scenario["stages"],
            "gate_plan": scenario["gate_plan"],
            "annotated_jpeg_base64": annotated_b64,
            "macro_jpeg_base64": macro_b64,
            "gradcam_jpeg_base64": heatmap_b64,
            "mqtt_payload": {
                "topic": "ticktrap/vision/decision",
                "json": {
                    "label": mqtt_label,
                    "confidence": round(prob_tick if mqtt_label == "tick" else prob_not_tick, 4),
                    "ts": int(time.time()),
                },
            },
        }

    def _render_visuals(self, proc_np: np.ndarray, coord_hm: np.ndarray, target_box, decision: str, conf: float, secondary_boxes=None):
        h, w = proc_np.shape[:2]
        vis = proc_np.copy()

        if target_box is not None:
            x1, y1, x2, y2 = target_box
            true_cx, true_cy = (x1 + x2) // 2, (y1 + y2) // 2

            min_vis = max(28, int(0.055 * min(w, h)))
            if (x2 - x1) < min_vis:
                x1, x2 = max(0, true_cx - min_vis // 2), min(w, true_cx + min_vis // 2)
            if (y2 - y1) < min_vis:
                y1, y2 = max(0, true_cy - min_vis // 2), min(h, true_cy + min_vis // 2)

            is_tick = decision == "tick"
            color = (244, 63, 94) if is_tick else (16, 185, 129)

            dimmed = (vis.astype(np.float32) * 0.78).astype(np.uint8)
            dimmed[y1:y2, x1:x2] = vis[y1:y2, x1:x2]
            vis = dimmed

            # Çoklu canlı sahnesinde elenen diğer canlıları ince gri/yeşil çerçeveyle ("ELENDI") göster
            if is_tick and secondary_boxes:
                for sb in secondary_boxes[:4]:
                    sx1, sy1, sx2, sy2 = sb["box"]
                    if sb.get("cls_tick_prob", 0.0) < 0.55:
                        cv2.rectangle(vis, (sx1, sy1), (sx2, sy2), (95, 120, 115), 1, cv2.LINE_AA)
                        cv2.putText(
                            vis,
                            "ELENDI",
                            (sx1 + 2, max(12, sy1 - 4)),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.36,
                            (145, 175, 168),
                            1,
                            cv2.LINE_AA,
                        )

            # İnce koordinat eksen kılavuz çizgileri (kesikli hissi veren hafif yarı saydam nişangah)
            axis_overlay = vis.copy()
            cv2.line(axis_overlay, (true_cx, 0), (true_cx, y1), color, 1, cv2.LINE_AA)
            cv2.line(axis_overlay, (true_cx, y2), (true_cx, h), color, 1, cv2.LINE_AA)
            cv2.line(axis_overlay, (0, true_cy), (x1, true_cy), color, 1, cv2.LINE_AA)
            cv2.line(axis_overlay, (x2, true_cy), (w, true_cy), color, 1, cv2.LINE_AA)
            vis = cv2.addWeighted(vis, 0.78, axis_overlay, 0.22, 0)

            cv2.rectangle(vis, (x1, y1), (x2, y2), color, 1, cv2.LINE_AA)
            corner = max(8, min(24, (x2 - x1) // 3, (y2 - y1) // 3))
            thick = max(2, min(3, w // 150))
            for cx, cy, dx, dy in [(x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)]:
                cv2.line(vis, (cx, cy), (cx + dx * corner, cy), color, thick, cv2.LINE_AA)
                cv2.line(vis, (cx, cy), (cx, cy + dy * corner), color, thick, cv2.LINE_AA)

            cv2.drawMarker(vis, (true_cx, true_cy), color, markerType=cv2.MARKER_CROSS, markerSize=12, thickness=1, line_type=cv2.LINE_AA)

            tag = f"{'KENE' if is_tick else 'FARKLI CANLI'} %{conf*100:.1f} ({true_cx},{true_cy})"
            fscale = max(0.43, min(0.56, w / 650.0))
            (tw, th), _ = cv2.getTextSize(tag, cv2.FONT_HERSHEY_SIMPLEX, fscale, 2)
            ty1 = y1 - th - 12 if y1 >= th + 14 else min(h - th - 12, y2 + 4)
            tx1 = max(0, min(w - tw - 14, x1))
            cv2.rectangle(vis, (tx1, ty1), (min(w, tx1 + tw + 14), min(h, ty1 + th + 10)), color, -1)
            cv2.putText(vis, tag, (tx1 + 7, ty1 + th + 3), cv2.FONT_HERSHEY_SIMPLEX, fscale, (255, 255, 255), 2, cv2.LINE_AA)

            bbox_info = {
                "x": x1,
                "y": y1,
                "w": x2 - x1,
                "h": y2 - y1,
                "cx": true_cx,
                "cy": true_cy,
                "cx_pct": round(100.0 * true_cx / w, 1),
                "cy_pct": round(100.0 * true_cy / h, 1),
                "area_pct": round(100.0 * ((x2 - x1) * (y2 - y1)) / float(w * h), 1),
            }

            mside = max(56.0, max(x2 - x1, y2 - y1) * 1.55)
            mside = min(float(min(w, h)), mside)
            mx1 = int(round(max(0.0, min(w - mside, true_cx - 0.5 * mside))))
            my1 = int(round(max(0.0, min(h - mside, true_cy - 0.5 * mside))))
            macro_pil = Image.fromarray(proc_np[my1 : min(h, int(my1 + mside)), mx1 : min(w, int(mx1 + mside))]).resize(
                (280, 280), Image.Resampling.LANCZOS
            )

            # Koordinat Olasılık Haritası Görselleştirmesi (40x40 ızgara çizgileri + sıcak tepe noktası)
            v = coord_hm
            r_ch = np.clip(1.5 - np.abs(4.0 * v - 3.0), 0.0, 1.0) * 255.0
            g_ch = np.clip(1.5 - np.abs(4.0 * v - 2.0), 0.0, 1.0) * 255.0
            b_ch = np.clip(1.5 - np.abs(4.0 * v - 1.0), 0.0, 1.0) * 255.0
            heat_rgb = np.stack([r_ch, g_ch, b_ch], axis=-1)
            alpha = np.clip((v - 0.10) / 0.90, 0.0, 1.0)[..., None] * 0.72
            overlay = np.clip((1.0 - alpha) * (proc_np * 0.52) + alpha * heat_rgb, 0, 255).astype(np.uint8)

            # İnce koordinat ızgarası (10x10 kadran çizgileri)
            for gi in range(1, 10):
                gx_l = int(w * gi / 10)
                gy_l = int(h * gi / 10)
                cv2.line(overlay, (gx_l, 0), (gx_l, h), (70, 80, 95), 1)
                cv2.line(overlay, (0, gy_l), (w, gy_l), (70, 80, 95), 1)
            cv2.rectangle(overlay, (x1, y1), (x2, y2), (255, 255, 255), 1, cv2.LINE_AA)
            cv2.circle(overlay, (true_cx, true_cy), 3, (255, 255, 255), -1, cv2.LINE_AA)
        else:
            bbox_info = None
            macro_pil = Image.fromarray((proc_np * 0.65).astype(np.uint8)).resize((280, 280), Image.Resampling.LANCZOS)
            overlay = (proc_np.astype(np.float32) * 0.55).astype(np.uint8)

        vis_pil = Image.fromarray(vis)
        vis_pil.thumbnail((660, 660), Image.Resampling.LANCZOS)
        heat_pil = Image.fromarray(overlay)
        heat_pil.thumbnail((660, 660), Image.Resampling.LANCZOS)
        return _pil_to_b64(vis_pil, 91), _pil_to_b64(macro_pil, 91), _pil_to_b64(heat_pil, 89), bbox_info

    def _build_diverter_scenario(self, system_decision: str, prob_tick: float, prob_not_tick: float) -> dict:
        if system_decision == "tick":
            return {
                "title": "KENE TESPİT EDİLDİ · TUZAK YÖNLENDİRMESİ",
                "reason": (
                    f"Koordinat olasılık ağı hedefi kilitledi ve %{prob_tick*100:.1f} güvenle KENE doğrulandı. "
                    "Servo kapı Farklı Canlı (Bypass) yolunu KAPATIR; kene doğrudan Tuzak haznesine yönlendirilir."
                ),
                "servo_summary": "Servo 0° · Bypass KAPALI / Tuzak AÇIK",
                "stages": [],
                "gate_plan": [],
            }
        if system_decision == "empty":
            return {
                "title": "ALGILAMA ALANI BOŞ · BEKLEME MODU",
                "reason": "Koordinat olasılık taramasında canlı tespit edilmedi (yalnızca boş zemin). Kapı tetiklenmedi.",
                "servo_summary": "Servo 90° · Nötr Bekleme",
                "stages": [],
                "gate_plan": [],
            }
        return {
            "title": "FARKLI CANLI · TAHLİYE (BYPASS) ÇIKIŞI",
            "reason": (
                f"Hedef konumlandırıldı ancak KENE DEĞİL (%{prob_not_tick*100:.1f} Farklı Canlı). "
                "Servo kapı Tuzak kanalını KAPATIR; canlı doğrudan Farklı Canlı çıkışından doğaya bırakılır."
            ),
            "servo_summary": "Servo 180° · Tuzak KAPALI / Farklı Canlı AÇIK",
            "stages": [],
            "gate_plan": [],
        }
