from django.db import models
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from django.db.models import signals
from django.dispatch import receiver
from django.db.models import Sum, Q
from django.core.exceptions import ValidationError
from django.db import transaction
from django.contrib import admin

class Currency(models.TextChoices):
    KD = 'KD', 'Kuwaiti Dinar'
    INR = 'INR', 'Indian Rupee'

class CustomManager(models.Manager):
    def monthly_summary(self, user, year, month):
        """Generate monthly summary for income, expenses, and transfers."""
        transactions = self.filter(
            user=user,
            date__year=year,
            date__month=month
        )
        income = transactions.filter(category__type='INCOME').aggregate(total=Sum('amount'))['total'] or 0
        expenses = transactions.filter(category__type='EXPENSE').aggregate(total=Sum('amount'))['total'] or 0
        transfers_out = Transfer.objects.filter(
            from_account__user=user,
            date__year=year,
            date__month=month
        ).aggregate(total=Sum('amount_sent'))['total'] or 0
        transfers_in = Transfer.objects.filter(
            to_account__user=user,
            date__year=year,
            date__month=month
        ).aggregate(total=Sum('amount_received'))['total'] or 0
        return {
            'income': income,
            'expenses': expenses,
            'transfers_out': transfers_out,
            'transfers_in': transfers_in,
            'net_balance': income - expenses - transfers_out + transfers_in
        }

    def yearly_summary(self, user, year):
        """Generate yearly summary by aggregating monthly data."""
        transactions = self.filter(user=user, date__year=year)
        income = transactions.filter(category__type='INCOME').aggregate(total=Sum('amount'))['total'] or 0
        expenses = transactions.filter(category__type='EXPENSE').aggregate(total=Sum('amount'))['total'] or 0
        transfers_out = Transfer.objects.filter(
            from_account__user=user,
            date__year=year
        ).aggregate(total=Sum('amount_sent'))['total'] or 0
        transfers_in = Transfer.objects.filter(
            to_account__user=user,
            date__year=year
        ).aggregate(total=Sum('amount_received'))['total'] or 0
        return {
            'income': income,
            'expenses': expenses,
            'transfers_out': transfers_out,
            'transfers_in': transfers_in,
            'net_balance': income - expenses - transfers_out + transfers_in
        }

class Account(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='accounts')
    name = models.CharField(max_length=100)
    currency = models.CharField(max_length=3, choices=Currency.choices)

    def __str__(self):
        return f"{self.name} ({self.currency}) - {self.user.username}"

class Dependent(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='dependents')
    name = models.CharField(max_length=100)
    relationship = models.CharField(max_length=100, blank=True)

    def __str__(self):
        return f"{self.name} ({self.user.username})"

class TransactionCategory(models.Model):
    name = models.CharField(max_length=100)
    type = models.CharField(
        max_length=10,
        choices=[('INCOME', 'Income'), ('EXPENSE', 'Expense')],
        default='EXPENSE'
    )

    def __str__(self):
        return self.name

class Transaction(models.Model):
    objects = CustomManager()
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='transactions')
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='transactions')
    category = models.ForeignKey(TransactionCategory, on_delete=models.SET_NULL, null=True, blank=True)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    date = models.DateField()
    description = models.TextField(blank=True)
    dependent = models.ForeignKey(Dependent, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['-date']

    def __str__(self):
        return f"{self.category} - {self.amount} {self.account.currency} on {self.date}"

class Transfer(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='transfers')
    from_account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='transfers_from')
    to_account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='transfers_to')
    amount_sent = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    exchange_rate = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        validators=[MinValueValidator(0)]
    )
    fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        default=0
    )
    amount_received = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    date = models.DateField()
    description = models.TextField(blank=True)

    def clean(self):
        if self.from_account.currency == self.to_account.currency:
            raise ValidationError("Transfer must be between different currencies (e.g., KD to INR).")

    def __str__(self):
        return f"Transfer {self.amount_sent} {self.from_account.currency} to {self.amount_received} {self.to_account.currency}"

class Loan(models.Model):
    class Status(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        CLOSED = 'CLOSED', 'Closed'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='loans')
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='loans')
    name = models.CharField(max_length=100)
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    monthly_installment = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    start_date = models.DateField()
    end_date = models.DateField()
    interest_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)]
    )
    total_installments = models.PositiveIntegerField()
    paid_installments = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)

    def pending_installments(self):
        return self.total_installments - self.paid_installments

    def __str__(self):
        return f"{self.name} ({self.account.currency}) - {self.status}"

class InstallmentPayment(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='installment_payments')
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    date = models.DateField()
    description = models.TextField(blank=True)

    def __str__(self):
        return f"Payment {self.amount} for {self.loan.name} on {self.date}"

class Saving(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='savings')
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='savings')
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)]
    )
    date = models.DateField()
    description = models.TextField(blank=True)

    def __str__(self):
        return f"Savings {self.amount} {self.account.currency}"

class DependentTransactionPurpose(models.Model):
    class Purpose(models.TextChoices):
        EDUCATION = 'EDUCATION', 'Education'
        MEDICAL = 'MEDICAL', 'Medical'
        LIVING_EXPENSES = 'LIVING_EXPENSES', 'Living Expenses'
        PERSONAL = 'PERSONAL', 'Personal'
        OTHER = 'OTHER', 'Other'

    transaction = models.ForeignKey(Transaction, on_delete=models.CASCADE, related_name='dependent_purposes')
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    notes = models.TextField(blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)  # New field

    def clean(self):
        """Ensure the transaction is associated with a dependent."""
        if not self.transaction.dependent:
            raise ValidationError("Transaction must be associated with a dependent.")

    def __str__(self):
        return f"{self.get_purpose_display()} for {self.transaction.dependent.name} on {self.transaction.date}"

# Signal to update Loan status when all installments are paid
@receiver(signals.post_save, sender=InstallmentPayment)
def update_loan_status(sender, instance, created, **kwargs):
    if created:
        loan = instance.loan
        loan.paid_installments = loan.payments.count()
        if loan.paid_installments >= loan.total_installments:
            loan.status = Loan.Status.CLOSED
        loan.save()

# Signal to create a transaction when savings is added, reducing account balance
@receiver(signals.post_save, sender=Saving)
def create_savings_transaction(sender, instance, created, **kwargs):
    if created:
        with transaction.atomic():
            savings_category, _ = TransactionCategory.objects.get_or_create(
                name='Savings',
                defaults={'type': 'EXPENSE'}
            )
            Transaction.objects.create(
                user=instance.user,
                account=instance.account,
                category=savings_category,
                amount=instance.amount,
                date=instance.date,
                description=f"Savings entry: {instance.description or 'Manual savings'}"
            )

# Signal to create a transaction when an installment payment is made, reducing account balance
@receiver(signals.post_save, sender=InstallmentPayment)
def create_installment_transaction(sender, instance, created, **kwargs):
    if created:
        with transaction.atomic():
            loan_payment_category, _ = TransactionCategory.objects.get_or_create(
                name='Loan Payment',
                defaults={'type': 'EXPENSE'}
            )
            Transaction.objects.create(
                user=instance.user,
                account=instance.loan.account,
                category=loan_payment_category,
                amount=instance.amount,
                date=instance.date,
                description=f"Loan payment for {instance.loan.name}: {instance.description or 'Installment payment'}"
            )

# Admin registration for all models
@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ('name', 'currency', 'user')
    list_filter = ('currency', 'user')
    search_fields = ('name', 'user__username')

@admin.register(Dependent)
class DependentAdmin(admin.ModelAdmin):
    list_display = ('name', 'relationship', 'user')
    list_filter = ('user',)
    search_fields = ('name', 'relationship')

@admin.register(TransactionCategory)
class TransactionCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'type')
    list_filter = ('type',)
    search_fields = ('name',)

@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ('category', 'amount', 'account', 'date', 'user', 'dependent')
    list_filter = ('date', 'account__currency', 'category__type', 'user', 'dependent')
    search_fields = ('description', 'category__name')
    date_hierarchy = 'date'

@admin.register(Transfer)
class TransferAdmin(admin.ModelAdmin):
    list_display = ('from_account', 'to_account', 'amount_sent', 'amount_received', 'date')
    list_filter = ('date', 'from_account__currency', 'to_account__currency')
    search_fields = ('description',)
    date_hierarchy = 'date'

@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ('name', 'account', 'total_amount', 'status', 'pending_installments')
    list_filter = ('status', 'account__currency')
    search_fields = ('name',)
    date_hierarchy = 'start_date'

@admin.register(InstallmentPayment)
class InstallmentPaymentAdmin(admin.ModelAdmin):
    list_display = ('loan', 'amount', 'date')
    list_filter = ('date', 'loan__name')
    search_fields = ('description',)
    date_hierarchy = 'date'

@admin.register(Saving)
class SavingAdmin(admin.ModelAdmin):
    list_display = ('account', 'amount', 'date')
    list_filter = ('date', 'account__currency')
    search_fields = ('description',)
    date_hierarchy = 'date'

@admin.register(DependentTransactionPurpose)
class DependentTransactionPurposeAdmin(admin.ModelAdmin):
    list_display = ('purpose', 'transaction', 'notes')
    list_filter = ('purpose',)
    search_fields = ('notes', 'purpose')
    date_hierarchy = 'transaction__date'