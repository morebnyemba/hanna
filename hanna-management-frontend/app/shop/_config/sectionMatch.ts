/**
 * Decides whether a product belongs on a section page. See the comment at the
 * top of ./categories.tsx for the rules.
 */

export interface SectionMatchable {
  name: string;
  description?: string | null;
  section?: string | null;
  category?: { name: string } | null;
}

export interface SectionRule {
  /** Top-level section page (e.g. 'appliances'): products assigned to it always show. */
  section?: string;
  /** Sub-page of a section (e.g. furniture/kitchen): keyword match, but never another section's products. */
  withinSection?: string;
  searchTerms: string[];
}

const escapeRegExp = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// Compiled once per term list (configs are module-level constants).
const cache = new WeakMap<string[], RegExp>();

function termsRegex(terms: string[]): RegExp {
  let re = cache.get(terms);
  if (!re) {
    // Match at the start of a word: "phone" hits "phones", not "headphones".
    const alternation = terms.map((t) => escapeRegExp(t.toLowerCase())).join('|');
    re = new RegExp(`(?:^|[^a-z0-9])(?:${alternation})`);
    cache.set(terms, re);
  }
  return re;
}

export function matchesKeywords(product: SectionMatchable, terms: string[]): boolean {
  if (terms.length === 0) return false;
  const haystack = `${product.name} ${product.description || ''} ${product.category?.name || ''}`.toLowerCase();
  return termsRegex(terms).test(haystack);
}

export function productMatchesSection(product: SectionMatchable, rule: SectionRule): boolean {
  const assigned = product.section || null;

  if (rule.section) {
    if (assigned) return assigned === rule.section;
    return matchesKeywords(product, rule.searchTerms);
  }

  if (rule.withinSection && assigned && assigned !== rule.withinSection) return false;
  return matchesKeywords(product, rule.searchTerms);
}
