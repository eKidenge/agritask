from django.urls import path
from . import views

urlpatterns = [
    # Wallet
    path('wallet/me/', views.MyWalletView.as_view(), name='pay-wallet-me'),
    path('wallet/topup/', views.WalletTopupView.as_view(), name='pay-wallet-topup'),
    path('wallet/withdraw/', views.WalletWithdrawView.as_view(), name='pay-wallet-withdraw'),

    # Escrow & payout creation
    path('escrow/initiate/', views.EscrowInitiateView.as_view(), name='pay-escrow-initiate'),
    path('payouts/initiate/', views.PayoutInitiateView.as_view(), name='pay-payout-initiate'),

    # Payments
    path('', views.PaymentListView.as_view(), name='pay-list'),
    path('<uuid:pk>/', views.PaymentDetailView.as_view(), name='pay-detail'),
    path('payouts/', views.PayoutListView.as_view(), name='pay-payouts'),

    # M-Pesa callbacks (public, allow-list)
    path('mpesa/stk/callback/', views.STKCallbackView.as_view(), name='pay-mpesa-stk-callback'),
    path('mpesa/b2c/result/', views.B2CResultCallbackView.as_view(), name='pay-mpesa-b2c-result'),
    path('mpesa/b2c/timeout/', views.B2CTimeoutCallbackView.as_view(), name='pay-mpesa-b2c-timeout'),
    path('mpesa/callbacks/', views.MpesaCallbackListView.as_view(), name='pay-mpesa-callbacks'),

    # Ledger (admin)
    path('ledger/accounts/', views.LedgerAccountListView.as_view(), name='pay-ledger-accounts'),
    path('ledger/entries/', views.LedgerEntryListView.as_view(), name='pay-ledger-entries'),

    # Reconciliation (admin)
    path('reconciliation/', views.ReconciliationListView.as_view(), name='pay-recon-list'),
    path('reconciliation/run/', views.ReconciliationRunView.as_view(), name='pay-recon-run'),
]