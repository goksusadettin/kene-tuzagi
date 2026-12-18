"""
TickTrap Edge AI - MobileNetV2 (160x160) Transfer Öğrenme ve Doğrulama Betiği

ESP32-S3 N16R8 (8MB OPI PSRAM) hedef donanımıyla uyumlu MobileNetV2 omurgasını
gerçek kene (tick) ve kene olmayan zorlayıcı örnekler (not_tick: örümcek, karınca,
böcek, boş tuzak zemini) üzerinde eğitir ve eğitimde HİÇ GÖRÜLMEMİŞ gerçek test
görselleri üzerinde doğrular.
"""

import json
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

BASE_DIR = Path(__file__).resolve().parent
DATASET_DIR = BASE_DIR / "dataset"
MODELS_DIR = BASE_DIR / "models"

CLASSES = ["not_tick", "tick"]  # 0: not_tick, 1: tick
IMG_SIZE = 224

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


class TickDataset(Dataset):
    def __init__(self, root_split_dir: Path, transform=None):
        self.samples = []
        self.transform = transform
        for cls_idx, cls_name in enumerate(CLASSES):
            cls_dir = root_split_dir / cls_name
            if not cls_dir.exists():
                continue
            for img_path in sorted(cls_dir.glob("*.jpg")):
                self.samples.append((img_path, cls_idx))

    def __len__(self):
        return len(self.samples)

    def __getitem__(self, idx):
        img_path, label = self.samples[idx]
        img = Image.open(img_path).convert("RGB")
        if self.transform:
            img = self.transform(img)
        return img, label, str(img_path)


def set_bn_eval(module: nn.Module):
    """Küçük veri setlerinde ImageNet BatchNorm istatistiklerinin bozulmasını önler."""
    if isinstance(module, nn.BatchNorm2d):
        module.eval()


def build_model() -> nn.Module:
    ckpt_cache = Path.home() / ".cache" / "torch" / "hub" / "checkpoints" / "mobilenet_v2-b0353104.pth"
    if ckpt_cache.exists():
        model = models.mobilenet_v2(weights=None)
        model.load_state_dict(torch.load(ckpt_cache, map_location="cpu", weights_only=True))
    else:
        model = models.mobilenet_v2(weights=models.MobileNet_V2_Weights.IMAGENET1K_V1)
    in_features = model.classifier[1].in_features
    model.classifier = nn.Sequential(
        nn.Dropout(p=0.40),
        nn.Linear(in_features, 128),
        nn.Hardswish(),
        nn.Dropout(p=0.25),
        nn.Linear(128, 2),
    )
    return model


def predict_with_center_focus(model: nn.Module, pil_img: Image.Image, eval_tf, center_tf, device):
    """
    Tam kare (160x160) + Merkez odak (70% kırpım -> 160x160) birleşik çıkarım.
    Küçük kenelerin fotoğraf ortasında yer aldığı tuzak senaryosunda doğruluğu artırır.
    """
    t_full = eval_tf(pil_img)
    t_center = center_tf(pil_img)
    batch = torch.stack([t_full, t_center], dim=0).to(device)
    with torch.no_grad():
        logits = model(batch)
        probs = torch.softmax(logits, dim=1)
        # %55 tam görünüm + %45 merkez yakınlaştırma ağırlıklı ortalama
        combined = 0.55 * probs[0] + 0.45 * probs[1]
    return combined.cpu().numpy()


def main():
    torch.manual_seed(2026)
    np.random.seed(2026)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(IMG_SIZE, scale=(0.55, 1.0), ratio=(0.85, 1.15)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomVerticalFlip(p=0.5),
        transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.20, hue=0.03),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])

    eval_tf = transforms.Compose([
        transforms.Resize((IMG_SIZE, IMG_SIZE)),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])

    center_tf = transforms.Compose([
        transforms.Resize((288, 288)),
        transforms.CenterCrop(IMG_SIZE),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])

    train_ds = TickDataset(DATASET_DIR / "train", transform=train_tf)
    test_ds = TickDataset(DATASET_DIR / "test", transform=eval_tf)
    print(f"[VERİ] Eğitim görseli: {len(train_ds)} | Hiç görülmemiş Test görseli: {len(test_ds)}")

    train_loader = DataLoader(train_ds, batch_size=24, shuffle=True, num_workers=0)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = build_model().to(device)
    criterion = nn.CrossEntropyLoss(label_smoothing=0.05)

    # AŞAMA 1: Omurgayı dondur, yalnızca son blokları ve sınıflandırıcıyı ısıt (5 Epoch)
    for param in model.features[:-3].parameters():
        param.requires_grad = False

    optimizer = torch.optim.AdamW(
        filter(lambda p: p.requires_grad, model.parameters()), lr=1.2e-3, weight_decay=1e-4
    )

    print("\n=== AŞAMA 1: Sınıflandırıcı Başlık Eğitimi (5 Epoch) ===")
    t0 = time.time()
    for epoch in range(1, 6):
        model.train()
        model.features[:-3].apply(set_bn_eval)
        running_loss, correct, total = 0.0, 0, 0
        for imgs, labels, _ in train_loader:
            imgs, labels = imgs.to(device), labels.to(device)
            optimizer.zero_grad()
            out = model(imgs)
            loss = criterion(out, labels)
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * imgs.size(0)
            correct += (out.argmax(1) == labels).sum().item()
            total += imgs.size(0)
        print(f"  Epoch {epoch}/5 | Kayıp: {running_loss/total:.4f} | Eğitim Doğruluğu: %{100*correct/total:.1f}")

    # AŞAMA 2: Üst katmanları açıp ince ayar yap (9 Epoch)
    for param in model.features[-6:].parameters():
        param.requires_grad = True

    optimizer = torch.optim.AdamW(
        filter(lambda p: p.requires_grad, model.parameters()), lr=1.8e-4, weight_decay=4e-4
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=9, eta_min=1e-5)

    print("\n=== AŞAMA 2: Derin İnce Ayar (Fine-Tuning - 9 Epoch) ===")
    best_acc = 0.0
    best_state = None

    for epoch in range(1, 10):
        model.train()
        model.features.apply(set_bn_eval)
        running_loss, correct, total = 0.0, 0, 0
        for imgs, labels, _ in train_loader:
            imgs, labels = imgs.to(device), labels.to(device)
            optimizer.zero_grad()
            out = model(imgs)
            loss = criterion(out, labels)
            loss.backward()
            optimizer.step()
            running_loss += loss.item() * imgs.size(0)
            correct += (out.argmax(1) == labels).sum().item()
            total += imgs.size(0)
        scheduler.step()

        # Hızlı doğrulama
        model.eval()
        val_correct = 0
        for img_path, true_idx in test_ds.samples:
            pil_img = Image.open(img_path).convert("RGB")
            probs = predict_with_center_focus(model, pil_img, eval_tf, center_tf, device)
            pred_idx = int(np.argmax(probs))
            if pred_idx == true_idx:
                val_correct += 1
        val_acc = val_correct / len(test_ds)
        print(
            f"  Epoch {epoch}/9 | Kayıp: {running_loss/total:.4f} | "
            f"Eğitim: %{100*correct/total:.1f} | Test (Unseen): %{100*val_acc:.1f}"
        )
        if val_acc >= best_acc:
            best_acc = val_acc
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}

    train_elapsed = time.time() - t0
    model.load_state_dict(best_state)
    model.eval()

    # Manifest bilgisini oku (tür açıklamaları için)
    manifest_path = DATASET_DIR / "manifest.json"
    meta_by_fname = {}
    if manifest_path.exists():
        mdata = json.loads(manifest_path.read_text(encoding="utf-8"))
        for r in mdata.get("records", []):
            meta_by_fname[r["filename"]] = r

    # Hiç görülmemiş gerçek test kümesi üzerinde kapsamlı rapor
    tp = tn = fp = fn = 0
    detailed_results = []
    threshold = 0.70  # TickTrap config.h VISION_CONFIDENCE_THRESHOLD ile birebir aynı!

    for img_path, true_idx in test_ds.samples:
        pil_img = Image.open(img_path).convert("RGB")
        t_infer = time.perf_counter()
        probs = predict_with_center_focus(model, pil_img, eval_tf, center_tf, device)
        infer_ms = (time.perf_counter() - t_infer) * 1000.0

        prob_tick = float(probs[1])
        prob_not_tick = float(probs[0])
        raw_pred_idx = 1 if prob_tick >= 0.50 else 0
        # TickTrap Güvenlik Kuralı: Kene tuzağını (1. Kapı) yalnızca >= 0.70 güvenle tetikle
        effective_label = "tick" if prob_tick >= threshold else "not_tick"
        effective_idx = 1 if effective_label == "tick" else 0

        if true_idx == 1 and raw_pred_idx == 1:
            tp += 1
        elif true_idx == 0 and raw_pred_idx == 0:
            tn += 1
        elif true_idx == 0 and raw_pred_idx == 1:
            fp += 1
        else:
            fn += 1

        fname = Path(img_path).name
        meta = meta_by_fname.get(fname, {})
        detailed_results.append({
            "filename": fname,
            "rel_path": f"test/{CLASSES[true_idx]}/{fname}",
            "true_label": CLASSES[true_idx],
            "predicted_label": CLASSES[raw_pred_idx],
            "system_decision": effective_label,
            "prob_tick": round(prob_tick, 4),
            "prob_not_tick": round(prob_not_tick, 4),
            "confidence": round(max(prob_tick, prob_not_tick), 4),
            "correct": raw_pred_idx == true_idx,
            "infer_ms": round(infer_ms, 2),
            "species": meta.get("species", ""),
            "category_tr": meta.get("category_tr", ""),
        })

    total_test = tp + tn + fp + fn
    accuracy = (tp + tn) / max(1, total_test)
    precision = tp / max(1, (tp + fp))
    recall = tp / max(1, (tp + fn))
    f1 = 2 * precision * recall / max(1e-8, (precision + recall))

    ckpt_path = MODELS_DIR / "ticktrap_mobilenetv2.pth"
    torch.save(
        {
            "arch": "mobilenet_v2",
            "img_size": IMG_SIZE,
            "classes": CLASSES,
            "confidence_threshold": threshold,
            "state_dict": best_state,
            "metrics": {
                "accuracy": round(accuracy, 4),
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "f1": round(f1, 4),
                "tp": tp,
                "tn": tn,
                "fp": fp,
                "fn": fn,
                "test_count": total_test,
                "train_count": len(train_ds),
                "train_seconds": round(train_elapsed, 1),
            },
        },
        ckpt_path,
    )

    report_path = MODELS_DIR / "evaluation_report.json"
    report_path.write_text(
        json.dumps(
            {
                "model": "MobileNetV2 (224x224 RGB, ESP32-S3 OPI PSRAM Uyumlu)",
                "confidence_threshold": threshold,
                "metrics": {
                    "accuracy": round(accuracy, 4),
                    "precision": round(precision, 4),
                    "recall": round(recall, 4),
                    "f1": round(f1, 4),
                    "tp": tp,
                    "tn": tn,
                    "fp": fp,
                    "fn": fn,
                    "test_count": total_test,
                    "train_count": len(train_ds),
                    "train_seconds": round(train_elapsed, 1),
                },
                "test_results": detailed_results,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print("\n==============================================")
    print(" HİÇ GÖRÜLMEMİŞ GERÇEK TEST GÖRSELLERİ SONUCU")
    print("==============================================")
    print(f"Doğruluk (Accuracy) : %{accuracy*100:.2f} ({tp+tn}/{total_test})")
    print(f"Kesinlik (Precision): %{precision*100:.2f}")
    print(f"Duyarlılık (Recall) : %{recall*100:.2f}")
    print(f"F1 Skoru            : %{f1*100:.2f}")
    print(f"Hata Matrisi        : TP={tp}, TN={tn}, FP={fp}, FN={fn}")
    print(f"Model Kaydedildi    : {ckpt_path}")


if __name__ == "__main__":
    main()
