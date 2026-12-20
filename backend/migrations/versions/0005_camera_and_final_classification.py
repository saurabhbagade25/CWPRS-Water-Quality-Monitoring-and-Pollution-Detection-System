"""Apply the finalized camera and overall classification vocabularies."""
from alembic import op
import sqlalchemy as sa

revision = "0005_camera_and_final_classification"
down_revision = "0004_project_named_sensor_classes"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    metadata = sa.MetaData()
    analyses = sa.Table("camera_analyses", metadata, autoload_with=bind)
    predictions = sa.Table("model_predictions", metadata, autoload_with=bind)

    # Previous IDs: 0 clear, 1 floating waste, 2 algae, 3 oil, 4 foam.
    # Current IDs: 1 normal, 2 muddy/discolored, 3 algae, 4 floating waste,
    # 5 surface contamination. Oil and foam both belong to class 5.
    camera_map = {0: 1, 1: 4, 2: 3, 3: 5, 4: 5}
    for row in bind.execute(sa.select(analyses.c.id, analyses.c.water_class,
                                      analyses.c.detections)).mappings():
        mapped = camera_map.get(row["water_class"])
        detections = dict(row["detections"] or {})
        detections["waterClass"] = mapped
        bind.execute(analyses.update().where(analyses.c.id == row["id"]).values(
            water_class=mapped, detections=detections))

    for row in bind.execute(sa.select(predictions.c.id, predictions.c.model_name,
                                      predictions.c.predicted_class, predictions.c.features)).mappings():
        if row["model_name"] == "camera-vision":
            mapped = camera_map.get(row["predicted_class"])
            features = dict(row["features"] or {})
            features["waterClass"] = mapped
            bind.execute(predictions.update().where(predictions.c.id == row["id"]).values(
                predicted_class=mapped, features=features))
        elif row["model_name"] == "final-water-quality-random-forest":
            # A binary/older final output cannot be relabeled as the new five
            # classes. Keep history/provenance but remove the incompatible result.
            bind.execute(predictions.update().where(predictions.c.id == row["id"]).values(
                predicted_class=None, confidence=None, probabilities=None, features={}))


def downgrade():
    # New camera classes merge oil/foam, and final classes are not reversible.
    pass
