from django.shortcuts import render, redirect
from .models import Account, Transaction, Transfer, Saving, DependentTransactionPurpose
from django.db.models import Sum
from datetime import datetime
from dateutil.relativedelta import relativedelta
import logging

# Set up logging for debugging
logger = logging.getLogger(__name__)

def index(request):
    if not request.user.is_authenticated:
        return redirect('login')  # Adjust to your login URL name

    user = request.user
    accounts = Account.objects.filter(user=user)
    account_summaries = {}
    # Fetch all transactions for the user, optimized with select_related
    transactions = Transaction.objects.filter(user=user).select_related('account', 'category', 'dependent')
    # Fetch all dependent purposes, optimized with select_related and prefetch_related
    dependent_purposes = DependentTransactionPurpose.objects.filter(transaction__user=user).select_related('transaction').prefetch_related('transaction__dependent', 'transaction__category', 'transaction__account')
    
    # Log fetched data for debugging
    logger.debug(f"User {user.username}: Found {transactions.count()} transactions")
    logger.debug(f"User {user.username}: Found {dependent_purposes.count()} dependent purposes")
    for purpose in dependent_purposes:
        logger.debug(f"Purpose ID: {purpose.id}, Transaction ID: {purpose.transaction.id}, Purpose: {purpose.get_purpose_display()}, Notes: {purpose.notes}")

    current_date = datetime.now()
    current_year = current_date.year
    current_month = current_date.month
    previous_date = current_date - relativedelta(months=1)
    previous_year = previous_date.year
    previous_month = previous_date.month

    for account in accounts:
        # Current month
        current_income = Transaction.objects.filter(
            account=account, category__type='INCOME', date__year=current_year, date__month=current_month
        ).aggregate(total=Sum('amount'))['total'] or 0
        current_expenses = Transaction.objects.filter(
            account=account, category__type='EXPENSE', date__year=current_year, date__month=current_month
        ).aggregate(total=Sum('amount'))['total'] or 0
        current_transfers_out = Transfer.objects.filter(
            from_account=account, date__year=current_year, date__month=current_month
        ).aggregate(total=Sum('amount_sent'))['total'] or 0
        current_transfers_in = Transfer.objects.filter(
            to_account=account, date__year=current_year, date__month=current_month
        ).aggregate(total=Sum('amount_received'))['total'] or 0
        current_net = current_income - current_expenses - current_transfers_out + current_transfers_in

        # Previous month
        previous_income = Transaction.objects.filter(
            account=account, category__type='INCOME', date__year=previous_year, date__month=previous_month
        ).aggregate(total=Sum('amount'))['total'] or 0
        previous_expenses = Transaction.objects.filter(
            account=account, category__type='EXPENSE', date__year=previous_year, date__month=previous_month
        ).aggregate(total=Sum('amount'))['total'] or 0
        previous_transfers_out = Transfer.objects.filter(
            from_account=account, date__year=previous_year, date__month=previous_month
        ).aggregate(total=Sum('amount_sent'))['total'] or 0
        previous_transfers_in = Transfer.objects.filter(
            to_account=account, date__year=previous_year, date__month=previous_month
        ).aggregate(total=Sum('amount_received'))['total'] or 0
        previous_net = previous_income - previous_expenses - previous_transfers_out + previous_transfers_in

        # Total balance (all time)
        all_income = Transaction.objects.filter(
            account=account, category__type='INCOME'
        ).aggregate(total=Sum('amount'))['total'] or 0
        all_expenses = Transaction.objects.filter(
            account=account, category__type='EXPENSE'
        ).aggregate(total=Sum('amount'))['total'] or 0
        all_transfers_out = Transfer.objects.filter(
            from_account=account
        ).aggregate(total=Sum('amount_sent'))['total'] or 0
        all_transfers_in = Transfer.objects.filter(
            to_account=account
        ).aggregate(total=Sum('amount_received'))['total'] or 0
        total_balance = all_income - all_expenses - all_transfers_out + all_transfers_in

        # Total savings
        total_savings = Saving.objects.filter(account=account).aggregate(total=Sum('amount'))['total'] or 0

        account_summaries[account.id] = {
            'current': {
                'income': current_income,
                'expenses': current_expenses,
                'transfers_out': current_transfers_out,
                'transfers_in': current_transfers_in,
                'net': current_net,
            },
            'previous': {
                'income': previous_income,
                'expenses': previous_expenses,
                'transfers_out': previous_transfers_out,
                'transfers_in': previous_transfers_in,
                'net': previous_net,
            },
            'total_balance': total_balance,
            'total_savings': total_savings,
        }

    context = {
        'accounts': accounts,
        'account_summaries': account_summaries,
        'dependent_purposes': dependent_purposes,
        'transactions': transactions,
    }
    return render(request, 'index.html', context)