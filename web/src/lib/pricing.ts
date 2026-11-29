import LITELLM from './litellm-prices.json';

/**
 * Model pricing and cost estimation for LLM Archive.
 *
 * Prices come from LiteLLM's public price table (src/lib/litellm-prices.json, refresh with
 * `pnpm prices`). Lookup is exact by model id (optionally with a provider prefix), never fuzzy:
 * a model that is not in the table has no price and its cost is shown as "?".
 */

export interface ModelPricing {
	id: string;                   // LiteLLM key that matched
	displayName: string;
	provider: string;
	inputPricePerM: number;       // uncached input, USD per 1M tokens
	cacheReadPricePerM: number;   // cache hit
	cacheWritePricePerM: number;  // cache creation
	outputPricePerM: number;      // output, reasoning/thinking included
}

export interface CostCalculation {
	totalCost: number | null;     // null = model not in the price table
	totalCostFormatted: string;
	userCostFormatted: string;
	plnFormatted: string;
	inputTokens: number;
	cacheMissTokens: number;
	cacheReadTokens: number;
	cacheWriteTokens: number;
	outputTokens: number;
	reasoningTokens: number;
	activeTokens: number;
	totalTokens: number;
	inputCost: number;
	cacheReadCost: number;
	cacheWriteCost: number;
	outputCost: number;
	isFreeTier: boolean;
	pricing: ModelPricing | null;
}

type PriceRow = [number, number, number | null, number | null, string];
const TABLE = (LITELLM as unknown as { models: Record<string, PriceRow> }).models;
const PROVIDER_PREFIXES = ['anthropic', 'openai', 'deepseek', 'gemini', 'xai', 'mistral', 'groq', 'openrouter'];
const EXTENDED_PREFIXES = [
	...PROVIDER_PREFIXES,
	'openrouter/anthropic',
	'openrouter/openai',
	'openrouter/google',
	'openrouter/deepseek',
	'openrouter/x-ai'
];
const LOCAL_PRICING: ModelPricing = {
	id: 'local', displayName: 'Local / Ollama (self-hosted)', provider: 'Local',
	inputPricePerM: 0, cacheReadPricePerM: 0, cacheWritePricePerM: 0, outputPricePerM: 0
};

const USD_TO_PLN_RATE = 3.90;

export const PRICES_UPDATED: string = LITELLM.updated;

function toPricing(id: string, row: PriceRow): ModelPricing {
	const [input, output, cacheRead, cacheWrite, provider] = row;
	return {
		id,
		displayName: id,
		provider,
		inputPricePerM: input,
		outputPricePerM: output,
		cacheReadPricePerM: cacheRead ?? input,
		cacheWritePricePerM: cacheWrite ?? input
	};
}

/**
 * Exact lookup of a model in the LiteLLM table. Handles display names (e.g. "Gemini 3.8 Flash (High)"),
 * variant suffixes like "(Thinking)", provider prefixes, date suffixes, and preview fallbacks.
 * Returns null for unknown models.
 */
export function getPricingForModel(modelName?: string, platform?: string): ModelPricing | null {
	const raw = (modelName || '').toLowerCase().trim();
	if (!raw) return null;
	if (raw.startsWith('ollama') || raw.startsWith('local') || (platform || '').toLowerCase() === 'ollama') {
		return LOCAL_PRICING;
	}

	// 1. Direct match
	if (TABLE[raw]) return toPricing(raw, TABLE[raw]);

	// 2. Remove parenthetical/bracketed variants like (High), (Thinking), [1m]
	const stripped = raw
		.replace(/\s*\([^)]*\)/g, '')
		.replace(/\s*\[[^\]]*\]/g, '')
		.trim();

	// 3. Slugify spaces and underscores to hyphens
	const slug = stripped.replace(/[\s_]+/g, '-').replace(/-+/g, '-').replace(/^-+|-+$/g, '');

	// 4. Strip trailing suffixes like -thinking, dates (-YYYYMMDD), -latest
	const noThinking = slug.replace(/-thinking$/, '');
	const undated = noThinking.replace(/-\d{8}$/, '').replace(/-latest$/, '');

	// 5. Extract bare names across slashes and handle dot/dash in versions (e.g. 3-7 vs 3.7)
	const baseForms = new Set([raw, stripped, slug, noThinking, undated]);
	for (const b of [...baseForms]) {
		baseForms.add(b.replace(/(\d+)-(\d+)/g, '$1.$2'));
		baseForms.add(b.replace(/(\d+)\.(\d+)/g, '$1-$2'));
	}

	const names = new Set<string>();
	for (const b of baseForms) {
		if (!b) continue;
		names.add(b);
		names.add(b.replace(/^models\//, ''));
		if (b.includes('/')) {
			names.add(b.slice(b.indexOf('/') + 1));
			names.add(b.slice(b.lastIndexOf('/') + 1));
		}
	}

	// 6. Platform-specific prefixing
	const plat = (platform || '').toLowerCase();
	if (plat === 'antigravity' || plat === 'gemini') {
		const geminiNames = [...names].filter(n => !n.startsWith('gemini-') && !n.includes('/'));
		for (const n of geminiNames) {
			names.add('gemini-' + n);
		}
	} else if (plat === 'claude_code' || plat === 'claude_web') {
		const claudeNames = [...names].filter(n => !n.startsWith('claude-') && !n.includes('/'));
		for (const n of claudeNames) {
			names.add('claude-' + n);
		}
	}

	// 7. Check exact forms first
	for (const n of names) {
		if (TABLE[n]) return toPricing(n, TABLE[n]);
	}

	// 8. Try with provider prefixes
	for (const p of EXTENDED_PREFIXES) {
		for (const n of names) {
			const candidate = `${p}/${n}`;
			if (TABLE[candidate]) return toPricing(candidate, TABLE[candidate]);
		}
	}

	// 9. Fallback to preview variants
	for (const n of names) {
		const prev = n.endsWith('-preview') ? n : n + '-preview';
		if (TABLE[prev]) return toPricing(prev, TABLE[prev]);
		for (const p of EXTENDED_PREFIXES) {
			const candidate = `${p}/${prev}`;
			if (TABLE[candidate]) return toPricing(candidate, TABLE[candidate]);
		}
	}

	return null;
}

function formatUsd(v: number): string {
	if (v >= 0.01) return `$${v.toFixed(2)}`;
	if (v > 0) return `$${v.toFixed(4)}`;
	return '$0.00';
}

/**
 * Cost of a token usage record.
 *
 * Providers count prompt tokens differently: Anthropic and Gemini input_tokens EXCLUDE cache reads and
 * writes, while OpenAI/DeepSeek-style input_tokens INCLUDE cached tokens.
 */
export function calculateTokenCost(
	usage: any,
	modelName?: string,
	platform?: string
): CostCalculation {
	const pricing = getPricingForModel(modelName, platform);
	const u = usage && typeof usage === 'object' ? usage : {};

	const inputTokens = Number(u.input_tokens ?? u.inputTokens ?? u.tokensIn ?? u.input ?? 0);
	const outputTokens = Number(u.output_tokens ?? u.outputTokens ?? u.tokensOut ?? u.output ?? 0);
	const cacheReadTokens = Number(
		u.cache_read_tokens ?? u.cacheReadTokens ?? u.cacheReads ?? u.cache_read ?? u.cache_read_input_tokens ?? u.cached_input_tokens ?? 0
	);
	const cacheWriteTokens = Number(
		u.cache_write_tokens ?? u.cacheWriteTokens ?? u.cacheWrites ?? u.cache_write ?? u.cache_creation_input_tokens ?? 0
	);
	const reasoningTokens = Number(
		u.thinking_tokens ?? u.reasoning_tokens ?? u.reasoning_output_tokens ?? u.thinkingTokens ?? 0
	);

	const plat = (platform || '').toLowerCase();
	const separateCacheInput =
		pricing?.provider === 'anthropic' ||
		pricing?.provider === 'gemini' ||
		plat === 'claude_code' ||
		plat === 'claude_web' ||
		plat === 'antigravity';
	let cacheMissTokens = inputTokens;
	if (!separateCacheInput) {
		if (inputTokens >= cacheReadTokens + cacheWriteTokens) {
			cacheMissTokens = inputTokens - cacheReadTokens - cacheWriteTokens;
		} else if (inputTokens >= cacheReadTokens) {
			cacheMissTokens = inputTokens - cacheReadTokens;
		}
	}

	const activeTokens = cacheMissTokens + outputTokens;
	const totalTokens = Number(u.total_tokens ?? u.totalTokens ?? u.total ?? 0) ||
		(separateCacheInput ? inputTokens + cacheReadTokens + cacheWriteTokens + outputTokens : inputTokens + outputTokens);

	const inputCost = pricing ? (cacheMissTokens / 1_000_000) * pricing.inputPricePerM : 0;
	const cacheReadCost = pricing ? (cacheReadTokens / 1_000_000) * pricing.cacheReadPricePerM : 0;
	const cacheWriteCost = pricing ? (cacheWriteTokens / 1_000_000) * pricing.cacheWritePricePerM : 0;
	const outputCost = pricing ? (outputTokens / 1_000_000) * pricing.outputPricePerM : 0;
	const totalCost = pricing ? inputCost + cacheReadCost + cacheWriteCost + outputCost : null;

	const totalCostFormatted = totalCost === null ? '?' : formatUsd(totalCost);
	const isFreeTier = (modelName || '').toLowerCase().includes('free');
	const userCostFormatted = isFreeTier ? '$0.00 (Free)' : totalCostFormatted;
	const pln = totalCost === null ? null : totalCost * USD_TO_PLN_RATE;
	const plnFormatted = pln === null ? '? zł' : pln >= 0.01 ? `${pln.toFixed(2)} zł` : `${pln.toFixed(3)} zł`;

	return {
		totalCost,
		totalCostFormatted,
		userCostFormatted,
		plnFormatted,
		inputTokens,
		cacheMissTokens,
		cacheReadTokens,
		cacheWriteTokens,
		outputTokens,
		reasoningTokens,
		activeTokens,
		totalTokens,
		inputCost,
		cacheReadCost,
		cacheWriteCost,
		outputCost,
		isFreeTier,
		pricing
	};
}

/**
 * Formats token count compactly (e.g., 3.48k, 3.26M, or 542).
 */
export function formatCompactTokens(count: number): string {
	if (!count || isNaN(count)) return '0';
	if (count >= 1_000_000) {
		return `${(count / 1_000_000).toFixed(2).replace(/\.00$/, '')}M`;
	}
	if (count >= 1_000) {
		return `${(count / 1_000).toFixed(1).replace(/\.0$/, '')}k`;
	}
	return count.toLocaleString('pl-PL');
}

/**
 * Full formatted token count with thousands separator.
 */
export function formatFullTokens(count: number): string {
	if (!count || isNaN(count)) return '0';
	return count.toLocaleString('pl-PL');
}
