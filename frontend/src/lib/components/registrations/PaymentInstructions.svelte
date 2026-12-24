<script lang="ts">
  /**
   * Swish QR + Bankgiro fallback for a pending_payment registration. Shared
   * between the verify page (inline, right after email confirmation) and
   * the payment-status recovery page (looked up later by reference code +
   * email, since the verify link is single-use).
   */
  import { locale, t } from 'svelte-i18n';
  import type { PaymentInstructionsPayload } from '$lib/api/types';
  import { currencyLabel, formatPrice } from '$lib/utils/currency';

  let {
    amount,
    currency,
    reference_code: referenceCode,
    swish_url: swishUrl,
    swish_qr_data_url: swishQrDataUrl,
    bankgiro_number: bankgiroNumber,
    payment_deadline: paymentDeadline = null
  }: PaymentInstructionsPayload = $props();

  // Swedish time wherever the guardian is, as in the payment email.
  const deadline = $derived(
    paymentDeadline
      ? new Intl.DateTimeFormat($locale === 'en' ? 'en-GB' : 'sv-SE', {
          dateStyle: 'long',
          timeStyle: 'short',
          timeZone: 'Europe/Stockholm'
        }).format(new Date(paymentDeadline))
      : null
  );
</script>

<div class="text-left">
  <p class="text-neutral-700 mb-4">
    {$t('register.paymentAmountLabel', { values: { amount: formatPrice(amount, $locale), currency: currencyLabel(currency) } })}
  </p>
  {#if deadline}
    <p class="text-neutral-700 mb-4" data-testid="payment-deadline">
      {$t('register.paymentDeadline', { values: { deadline } })}
    </p>
  {/if}

  {#if swishUrl}
    <div class="border border-neutral-200 rounded-card p-4 bg-neutral-50 mb-3 text-center">
      <p class="text-sm font-semibold text-neutral-700 mb-2">{$t('register.paymentSwishTitle')}</p>
      {#if swishQrDataUrl}
        <img
          src={swishQrDataUrl}
          alt={$t('register.paymentSwishQrAlt')}
          class="mx-auto w-48 h-48 mb-2"
        />
      {/if}
      <a
        href={swishUrl}
        class="inline-flex items-center min-h-11 sm:min-h-0 px-4 py-2 bg-primary-600 text-white font-semibold rounded-button hover:bg-primary-700 transition-colors"
      >
        {$t('register.paymentOpenSwish')}
      </a>
    </div>
  {/if}

  {#if bankgiroNumber}
    <div class="border border-neutral-200 rounded-card p-4 bg-neutral-50 mb-3">
      <p class="text-sm font-semibold text-neutral-700 mb-1">{$t('register.paymentBankgiroTitle')}</p>
      <p class="text-sm text-neutral-700">
        {$t('register.paymentBankgiroInstructions', { values: { bankgiro: bankgiroNumber, code: referenceCode } })}
      </p>
    </div>
  {/if}

  <p class="text-sm text-neutral-600">
    {$t('register.referenceCode', { values: { code: referenceCode } })}
  </p>
</div>
