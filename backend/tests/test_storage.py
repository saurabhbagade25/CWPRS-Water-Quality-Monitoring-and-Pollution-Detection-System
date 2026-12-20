from app.storage import LocalStorage


def test_local_storage_writes_and_retrieves(tmp_path):
    store = LocalStorage()
    store.root = tmp_path
    store.upload("device/image.jpg", b"image-bytes")
    assert store.exists("device/image.jpg")
    assert open(store.path("device/image.jpg"), "rb").read() == b"image-bytes"


def test_storage_rejects_path_traversal(tmp_path):
    store = LocalStorage()
    store.root = tmp_path
    try:
        store.path("../outside")
    except ValueError:
        pass
    else:
        raise AssertionError("path traversal should be rejected")
