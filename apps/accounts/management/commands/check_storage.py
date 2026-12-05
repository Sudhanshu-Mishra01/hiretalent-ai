from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Write, read back and delete a small file in default storage to confirm uploads will persist'

    def handle(self, *args, **kwargs):
        storage = storages['default']
        backend = type(storage).__name__
        try:
            name = storage.save('healthcheck/storage-check.txt', ContentFile(b'ok'))
            with storage.open(name) as f:
                assert f.read() == b'ok'
            storage.delete(name)
        except Exception as exc:
            # Never block boot: report the failure so it shows up in the host's logs.
            self.stderr.write(f'STORAGE CHECK FAILED ({backend}): {exc!r}')
            return
        self.stdout.write(self.style.SUCCESS(f'Storage check OK ({backend})'))
