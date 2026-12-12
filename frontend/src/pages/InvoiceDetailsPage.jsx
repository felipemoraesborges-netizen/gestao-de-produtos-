import React, { useEffect, useState } from 'react';
import { ArrowLeft, FileText } from 'lucide-react';
import ConfigPanel from '../components/ConfigPanel';
import MetricCards from '../components/MetricCards';
import ProductTable from '../components/ProductTable';
import { calculateMetrics, downloadCalculatedCsv, getInvoiceDetails, saveInvoicePricing } from '../services/api';

const formatBRL = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });

export default function InvoiceDetailsPage({ accessKey, onBack, showToast }) {
  const [detail, setDetail] = useState(null);
  const [config, setConfig] = useState(null);
  const [calculation, setCalculation] = useState(null);
  const [loadError, setLoadError] = useState('');
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    getInvoiceDetails(accessKey, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        setDetail(data);
        setConfig(data.configuracao);
        setCalculation({ config: data.configuracao, produtos: data.produtos, resumo: data.resumo });
      })
      .catch((err) => {
        if (!controller.signal.aborted) setLoadError(err.message);
      });
    return () => controller.abort();
  }, [accessKey, loadAttempt]);

  const products = detail?.produtos;
  useEffect(() => {
    if (!products || !config || calculation?.config === config) return;

    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await calculateMetrics({ ...config, produtos: products }, controller.signal);
        if (!controller.signal.aborted) setCalculation({ config, ...result });
      } catch (err) {
        if (!controller.signal.aborted) showToast(err.message, 'error');
      }
    }, 200);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [products, config, calculation, showToast]);

  const updateConfig = (field, value) => setConfig((previous) => ({ ...previous, [field]: value }));

  const save = async () => {
    setSaving(true);
    try {
      const result = await saveInvoicePricing(accessKey, config);
      showToast(result.message, 'success');
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setSaving(false);
    }
  };

  const exportCsv = async () => {
    if (calculation.config !== config) {
      showToast('Aguarde o recálculo para exportar os valores atualizados.', 'info');
      return;
    }
    try {
      await downloadCalculatedCsv(calculation.produtos);
      showToast('Planilha CSV exportada com sucesso!', 'success');
    } catch (err) {
      showToast(err.message, 'error');
    }
  };

  const nota = detail?.nota;

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
      <button
        type="button"
        onClick={onBack}
        disabled={saving}
        className="mb-5 inline-flex items-center gap-2 rounded-lg px-2 py-1.5 text-sm font-semibold text-brand-700 hover:bg-brand-50 focus-visible:outline focus-visible:outline-brand-500 disabled:opacity-50 dark:text-brand-300 dark:hover:bg-brand-500/10"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        Voltar ao histórico
      </button>

      {loadError && (
        <div className="rounded-2xl border border-slate-200 bg-white p-6 dark:border-zinc-800 dark:bg-zinc-900">
          <p role="alert" className="text-sm text-rose-600 dark:text-rose-400">{loadError}</p>
          <button
            type="button"
            onClick={() => {
              setLoadError('');
              setLoadAttempt((attempt) => attempt + 1);
            }}
            className="mt-3 rounded-lg bg-brand-600 px-3 py-2 text-xs font-bold text-white hover:bg-brand-700"
          >
            Tentar novamente
          </button>
        </div>
      )}

      {!detail && !loadError && (
        <p role="status" className="rounded-2xl border border-slate-200 bg-white p-6 text-sm dark:border-zinc-800 dark:bg-zinc-900">
          Carregando nota fiscal...
        </p>
      )}

      {nota && (
        <section className="mb-6 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-zinc-800 dark:bg-zinc-900 sm:p-6">
          <h1 className="flex items-center gap-2.5 text-2xl font-extrabold text-slate-800 dark:text-white">
            <FileText className="h-6 w-6 text-brand-600" aria-hidden="true" />
            NF-e Nº {nota.numero || 'S/N'}
          </h1>
          <p className="mt-1 text-sm font-semibold text-slate-500 dark:text-zinc-400">{nota.fornecedor}</p>
          <dl className="mt-5 grid grid-cols-2 gap-4 text-sm sm:grid-cols-3 lg:grid-cols-6">
            {[
              ['Série', nota.serie],
              ['CNPJ', nota.cnpj_emit],
              ['Emissão', nota.data_emissao],
              ['Valor total', formatBRL.format(nota.valor_total ?? 0)],
              ['Importada em', nota.data_importacao],
              ['Arquivo original', nota.arquivo_original],
            ].map(([label, value]) => (
              <div key={label} className="min-w-0">
                <dt className="text-xs font-semibold text-slate-500 dark:text-zinc-400">{label}</dt>
                <dd className="mt-1 break-words font-medium">{value || '—'}</dd>
              </div>
            ))}
            <div className="col-span-full">
              <dt className="text-xs font-semibold text-slate-500 dark:text-zinc-400">Chave de acesso</dt>
              <dd className="mt-1 break-all font-mono text-xs">{nota.chave_acesso}</dd>
            </div>
          </dl>
        </section>
      )}

      {detail?.aviso && (
        <p role="status" className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
          {detail.aviso}
        </p>
      )}

      {config && calculation && (
        <fieldset disabled={saving} className="min-w-0">
          <legend className="sr-only">Precificação desta nota</legend>
          <ConfigPanel
            markup={config.markup}
            setMarkup={(value) => updateConfig('markup', value)}
            markupMax={5000}
            custoAdicional={config.custo_adicional_unitario}
            setCustoAdicional={(value) => updateConfig('custo_adicional_unitario', value)}
            selectedTaxes={config.impostos_selecionados}
            setSelectedTaxes={(value) => updateConfig('impostos_selecionados', value)}
            onSaveAsDefault={save}
            isSavingDefault={saving}
            saveLabel="Salvar ajustes nesta nota"
          />
          <MetricCards resumo={calculation.resumo} />
          <ProductTable
            produtos={calculation.produtos}
            unidadesPorEmbalagem={config.unidades_por_embalagem}
            onUpdateUnidade={(id, value) => setConfig((previous) => ({
              ...previous,
              unidades_por_embalagem: { ...previous.unidades_por_embalagem, [id]: value },
            }))}
            onExportCsv={exportCsv}
          />
        </fieldset>
      )}
    </div>
  );
}
