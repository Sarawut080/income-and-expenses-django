"""Management command to execute due recurring transaction rules."""

import datetime

from django.core.management.base import BaseCommand, CommandError

from apps.transactions.services import RecurringService


class Command(BaseCommand):
    help = "สร้างรายการอัตโนมัติจากกฎรายการประจำที่ถึงกำหนด"

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            type=str,
            default=None,
            help="วันที่อ้างอิงในรูปแบบ YYYY-MM-DD (ค่าเริ่มต้นคือวันนี้)",
        )

    def handle(self, *args, **options):
        date_str = options.get("date")
        as_of_date = None
        if date_str:
            try:
                as_of_date = datetime.date.fromisoformat(date_str)
            except ValueError as exc:
                raise CommandError("รูปแบบวันที่ไม่ถูกต้อง ใช้ YYYY-MM-DD") from exc

        count = RecurringService.process_due_rules(as_of_date=as_of_date)
        self.stdout.write(self.style.SUCCESS(f"สร้างรายการประจำแล้ว {count} รายการ"))
