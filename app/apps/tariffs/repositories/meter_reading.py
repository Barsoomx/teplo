from apps.core.repositories.write_lock import lock_for_update
from apps.tariffs.domain.meter import MeterReadingDraft, MeterReadingRecord
from apps.tariffs.models import MeterReading


class MeterReadingRepository:
    @staticmethod
    def readings() -> list[MeterReadingRecord]:
        return [_record(reading) for reading in MeterReading.objects.order_by('taken_at')]

    @staticmethod
    def readings_for_update() -> list[MeterReadingRecord]:
        lock_for_update(MeterReading.objects.all())
        return MeterReadingRepository.readings()

    @staticmethod
    def add(draft: MeterReadingDraft) -> MeterReadingRecord:
        return _record(
            MeterReading.objects.create(
                taken_at=draft.taken_at,
                t1_kwh=draft.t1_kwh,
                t2_kwh=draft.t2_kwh,
                note=draft.note,
            ),
        )

    @staticmethod
    def update(reading_id: int, draft: MeterReadingDraft) -> MeterReadingRecord:
        MeterReading.objects.filter(pk=reading_id).update(
            taken_at=draft.taken_at,
            t1_kwh=draft.t1_kwh,
            t2_kwh=draft.t2_kwh,
            note=draft.note,
        )
        return _record(MeterReading.objects.get(pk=reading_id))

    @staticmethod
    def delete(reading_id: int) -> None:
        MeterReading.objects.filter(pk=reading_id).delete()


def _record(reading: MeterReading) -> MeterReadingRecord:
    return MeterReadingRecord(
        id=reading.pk,
        taken_at=reading.taken_at,
        t1_kwh=reading.t1_kwh,
        t2_kwh=reading.t2_kwh,
        note=reading.note,
    )
