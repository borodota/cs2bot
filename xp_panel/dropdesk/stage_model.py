"""A small, optional ONNX classifier for offline UI stages, not object detection."""

import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from .calibration import SCREENS
from .recordings import decode_frame

INPUT_SIZE = 32 * 18
MODEL_ID = "DropDesk.Screen.v1"


def features(frame):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (32, 18), interpolation=cv2.INTER_AREA).astype(np.float32).reshape(-1)
    small -= small.mean()
    length = np.linalg.norm(small)
    if length < 1:
        raise ValueError("Однотонный кадр не годится для сравнения")
    return small / length


def build(records, holdout):
    """Fit class prototypes from other recording sessions; evaluate only the holdout."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    train, validation = {}, []
    seen = {}
    for row in records:
        label = row["label"]
        if label not in SCREENS:
            raise ValueError("Проверьте подписи этапов интерфейса")
        test = row["collection"] == holdout
        f = features(decode_frame(row["png"]))
        digest = hashlib.sha256(f.tobytes()).digest()
        if seen.setdefault(digest, (label, test)) != (label, test):
            raise ValueError("Один и тот же кадр размечен по-разному или попал в обе выборки")
        if test:
            validation.append((f, label))
        else:
            train.setdefault(label, []).append(f)
    labels = sorted(train)
    if len(labels) < 2 or set(labels) != {label for _, label in validation}:
        raise ValueError("Нужны две разные записи, в каждой минимум два одинаковых класса экранов")
    centers = np.stack([np.mean(train[k], axis=0) for k in labels], axis=1).astype(np.float32)
    centers /= np.maximum(1e-8, np.linalg.norm(centers, axis=0))
    graph = helper.make_graph(
        [helper.make_node("MatMul", ["screen", "centers"], ["similarity"])],
        MODEL_ID,
        [helper.make_tensor_value_info("screen", TensorProto.FLOAT, [1, INPUT_SIZE])],
        [helper.make_tensor_value_info("similarity", TensorProto.FLOAT, [1, len(labels)])],
        initializer=[numpy_helper.from_array(centers, name="centers")],
    )
    model = helper.make_model(
        graph, producer_name=MODEL_ID, opset_imports=[helper.make_opsetid("", 17)], ir_version=9
    )
    helper.set_model_props(model, {"labels": json.dumps(labels)})
    onnx.checker.check_model(model)
    raw = model.SerializeToString()
    evaluator = StageModel(raw)
    errors = [
        {"true": label, "predicted": pred}
        for f, label in validation
        if (pred := evaluator.predict_vector(f)[0]) != label
    ]
    return raw, {
        "holdout": holdout,
        "train_frames": sum(map(len, train.values())),
        "test_frames": len(validation),
        "errors": errors,
        "accuracy": 1 - len(errors) / len(validation),
    }


class StageModel:
    """Load only DropDesk's bounded prototype matrix, with no custom operators."""

    def __init__(self, raw: bytes):
        import onnx
        import onnxruntime as rt

        rt.disable_telemetry_events()
        if not (0 < len(raw) < 256_000):
            raise ValueError("Ожидается модель экранов DropDesk до 256 КБ")
        model = onnx.load_model_from_string(raw)
        graph = model.graph
        if (
            model.producer_name != MODEL_ID
            or len(graph.node) != 1
            or graph.node[0].op_type != "MatMul"
            or graph.node[0].domain
            or graph.node[0].attribute
            or model.functions
            or len(graph.initializer) != 1
            or graph.sparse_initializer
            or graph.initializer[0].external_data
            or graph.initializer[0].data_location != 0
        ):
            raise ValueError("Поддерживаются только модели экранов, созданные этой панелью")
        meta = {p.key: p.value for p in model.metadata_props}
        self.labels = json.loads(meta.get("labels", "[]"))
        if (
            not isinstance(self.labels, list)
            or not 2 <= len(self.labels) <= len(SCREENS)
            or not all(isinstance(s, str) and s in SCREENS for s in self.labels)
            or len(set(self.labels)) != len(self.labels)
            or list(graph.initializer[0].dims) != [INPUT_SIZE, len(self.labels)]
            or graph.initializer[0].data_type != onnx.TensorProto.FLOAT
        ):
            raise ValueError("Неверная структура модели экранов")
        onnx.checker.check_model(model)
        options = rt.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        self.session = rt.InferenceSession(raw, options, providers=["CPUExecutionProvider"])

    @classmethod
    def open(cls, path: Path):
        if path.stat().st_size > 256_000:
            raise ValueError("Слишком большой файл модели")
        return cls(path.read_bytes())

    def predict_vector(self, f):
        scores = self.session.run(["similarity"], {"screen": f.reshape(1, INPUT_SIZE)})[0][0]
        best = int(np.argmax(scores))
        return self.labels[best], float(scores[best])

    def predict(self, frame):
        return self.predict_vector(features(frame))
