/** Spanish fashion localization, colour swatches, and explainable recommendation badges. */

const NAMES: Record<string, string> = {
  'T-shirt': 'Camiseta',
  Top: 'Top',
  'Vest top': 'Top de tirantes',
  Sweater: 'Suéter de punto',
  Cardigan: 'Cárdigan',
  Jacket: 'Chaqueta',
  Blazer: 'Blazer sastre',
  Coat: 'Abrigo',
  Dress: 'Vestido',
  Skirt: 'Falda',
  Trousers: 'Pantalón',
  Shorts: 'Shorts',
  'Leggings/Tights': 'Leggings',
  Shirt: 'Camisa',
  Blouse: 'Blusa',
  Hoodie: 'Hoodie',
  Sweatshirt: 'Sudadera',
  'Polo shirt': 'Camisa polo',
  'Jumpsuit/Playsuit': 'Jumpsuit',
  Bodysuit: 'Body',
  'Garment Set': 'Conjunto dos piezas',
  'Pyjama set': 'Conjunto pijama',
  'Pyjama bottom': 'Pantalón pijama',
  'Pyjama jumpsuit/playsuit': 'Mono de descanso',
  'Night gown': 'Camisón',
  Bra: 'Bralette / Sujetador',
  'Underwear bottom': 'Ropa interior',
  'Underwear Tights': 'Medias',
  'Underwear body': 'Body interior',
  'Underwear set': 'Conjunto interior',
  Socks: 'Calcetines',
  'Bikini top': 'Top de bikini',
  'Swimwear bottom': 'Bikini inferior',
  'Swimwear set': 'Conjunto de baño',
  Swimsuit: 'Traje de baño',
  Sneakers: 'Sneakers',
  Boots: 'Botas',
  Sandals: 'Sandalias',
  Ballerinas: 'Bailarinas',
  Pumps: 'Zapatos de salón',
  'Flip flop': 'Sandalias planas',
  'Flat shoe': 'Zapato plano',
  'Heels': 'Tacones',
  Bag: 'Bolso',
  Backpack: 'Mochila',
  Wallet: 'Cartera',
  'Hat/beanie': 'Gorro tejido',
  Beanie: 'Beanie',
  'Cap/peaked': 'Gorra',
  'Hat/brim': 'Sombrero',
  Scarf: 'Bufanda',
  Gloves: 'Guantes',
  Belt: 'Cinturón',
  Sunglasses: 'Gafas de sol',
  Earring: 'Pendientes',
  Necklace: 'Collar',
  Ring: 'Anillo',
  Bracelet: 'Pulsera',
  'Hair/alice band': 'Diadema',
  'Hair string': 'Coletero',
  'Hair clip': 'Broche de cabello',
  'Other accessories': 'Accesorio',
  Dungarees: 'Overol',
  Outdoor: 'Prenda exterior',
  Unknown: 'Prenda de colección',
  // Colours
  Black: 'Negro',
  White: 'Blanco',
  'Off White': 'Blanco hueso',
  Beige: 'Beige',
  'Light Beige': 'Beige arena',
  'Dark Beige': 'Beige tostado',
  'Greyish Beige': 'Greige',
  Grey: 'Gris medio',
  'Dark Grey': 'Gris antracita',
  'Light Grey': 'Gris perla',
  Blue: 'Azul',
  'Dark Blue': 'Azul marino',
  'Light Blue': 'Azul cielo',
  Green: 'Verde',
  'Dark Green': 'Verde bosque',
  'Light Green': 'Verde salvia',
  'Greenish Khaki': 'Caqui oliva',
  Pink: 'Rosa',
  'Light Pink': 'Rosa empolvado',
  'Dark Pink': 'Rosa intenso',
  Red: 'Rojo',
  'Dark Red': 'Borgoña',
  Yellow: 'Amarillo',
  'Light Yellow': 'Amarillo mantequilla',
  'Dark Yellow': 'Mostaza',
  'Yellowish Brown': 'Camel',
  Orange: 'Terracota / Naranja',
  'Light Orange': 'Durazno',
  'Dark Orange': 'Óxido',
  Purple: 'Morado',
  'Light Purple': 'Lavanda',
  'Dark Purple': 'Ciruela',
  Brown: 'Marrón chocolate',
  'Dark Brown': 'Espresso',
  Turquoise: 'Turquesa',
  'Light Turquoise': 'Aguamarina',
  'Dark Turquoise': 'Petróleo',
  Silver: 'Plata',
  Gold: 'Dorado',
  Transparent: 'Cristal',
  Other: 'Multitono',
  // Patterns
  Solid: 'Liso',
  Stripe: 'Rayas',
  'All over pattern': 'Estampado integral',
  Melange: 'Jaspeado',
  Denim: 'Denim',
  Check: 'Cuadros',
  Dot: 'Lunares',
  'Front print': 'Gráfico frontal',
  'Placement print': 'Estampado localizado',
  'Mixed solid/pattern': 'Mixto liso/estampado',
  'Other pattern': 'Diseño geométrico',
  Jacquard: 'Jacquard',
  Argyle: 'Rombos',
  Contrast: 'Contraste',
  Metallic: 'Acabado metálico',
  Sequins: 'Lentejuelas',
  Embroidery: 'Bordado',
  Lace: 'Encaje',
  Chambray: 'Chambray',
  'Color blocking': 'Bloques de color',
};

const SECTIONS: Record<string, string> = {
  Ladieswear: 'Mujer',
  Menswear: 'Hombre',
  Divided: 'Divided · Joven',
  Sport: 'H&M Move · Sport',
  'Baby/Children': 'Niños y Bebé',
  Other: 'Otras colecciones',
};

const COLOUR_HEX: Record<string, string> = {
  Black: '#181818',
  White: '#F7F7F5',
  'Off White': '#EFECE4',
  Beige: '#D5C5AE',
  'Light Beige': '#E6DCCB',
  'Dark Beige': '#B39C7D',
  'Greyish Beige': '#C9C2B6',
  Grey: '#8D8E91',
  'Dark Grey': '#454649',
  'Light Grey': '#CFCFD2',
  Blue: '#2E5B9A',
  'Dark Blue': '#1B2A4A',
  'Light Blue': '#9BBCE0',
  Green: '#3C7A53',
  'Dark Green': '#1F422E',
  'Light Green': '#A9CBB2',
  'Greenish Khaki': '#6E7353',
  Pink: '#DF829C',
  'Light Pink': '#F1C6D3',
  'Dark Pink': '#B54268',
  Red: '#B8292F',
  'Dark Red': '#681823',
  Yellow: '#E2BD42',
  'Light Yellow': '#F4E59E',
  'Dark Yellow': '#B88B1E',
  'Yellowish Brown': '#B7834B',
  Orange: '#D86A38',
  'Light Orange': '#F0B08A',
  'Dark Orange': '#9E431E',
  Purple: '#6F4988',
  'Light Purple': '#C4B0D9',
  'Dark Purple': '#442654',
  Brown: '#6E4A37',
  'Dark Brown': '#3E271D',
  Turquoise: '#3F9BA3',
  'Light Turquoise': '#9ED6DA',
  'Dark Turquoise': '#1E626B',
  Silver: '#C0C3C8',
  Gold: '#C8A45D',
};

export interface ReasonMeta {
  short: string;
  explanation: string;
  tone: 'recent' | 'variant' | 'cooc' | 'latent' | 'content' | 'popular';
  arcColor: string;
}

export const REASON_META: Record<string, ReasonMeta> = {
  recent_purchase: {
    short: 'Recompra afín',
    explanation: 'Basada en tus compras recientes (con mayor peso en las últimas 2 a 8 semanas).',
    tone: 'recent',
    arcColor: '#E6B88A',
  },
  same_product_variant: {
    short: 'Variante de color',
    explanation: 'Otro color o estampado de un modelo que ya aparece en tu historial.',
    tone: 'variant',
    arcColor: '#F2C6A0',
  },
  frequently_bought_together: {
    short: 'Combina con tu historial',
    explanation: 'Suele comprarse en la misma canasta junto con prendas de tu historial (BM25).',
    tone: 'cooc',
    arcColor: '#5EC2F2',
  },
  latent_style_match: {
    short: 'Estilo similar · SVD',
    explanation: 'Cercana a tus gustos dentro del espacio latente SVD de 64 dimensiones.',
    tone: 'latent',
    arcColor: '#6BE0B0',
  },
  content_similar: {
    short: 'Corte y tela similar',
    explanation: 'Parecida en tipo de prenda, textura y descripción según TF-IDF.',
    tone: 'content',
    arcColor: '#D49BFF',
  },
  popular_for_segment: {
    short: 'Popular en tu perfil',
    explanation: 'De lo más vendido esta semana en tu sección y rango de edad.',
    tone: 'popular',
    arcColor: '#FFBE5C',
  },
  popular_7d: {
    short: 'Tendencia 7 días',
    explanation: 'Entre las prendas más vendidas del catálogo en los últimos 7 días.',
    tone: 'popular',
    arcColor: '#FFBE5C',
  },
};

export const SECTION_GALAXY_COLORS: string[] = [
  '#E06D53', // Ladieswear - editorial terracotta
  '#E8C56B', // Baby/Children - warm champagne
  '#C968A0', // Divided - editorial magenta
  '#4D9DE0', // Menswear - tailored cobalt
  '#3BB28A', // Sport - technical emerald
  '#9A968E', // Other - warm stone
];

export function labelEs(raw?: string | null, fallback = 'Prenda'): string {
  if (!raw) return fallback;
  return NAMES[raw] ?? raw;
}

export function sectionEs(raw?: string | null, fallback = 'Todas las colecciones'): string {
  if (!raw) return fallback;
  return SECTIONS[raw] ?? raw;
}

export function colourHex(raw?: string | null): string {
  if (!raw) return '#B8B4AC';
  return COLOUR_HEX[raw] ?? '#B8B4AC';
}

export function getReasonMeta(reason?: string | null): ReasonMeta {
  if (!reason) return REASON_META.popular_7d;
  return REASON_META[reason] ?? REASON_META.popular_7d;
}

export function formatInt(n?: number | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return '0';
  return new Intl.NumberFormat('es-MX').format(Math.round(n));
}

export function formatPct(v?: number | null, digits = 1): string {
  if (v === undefined || v === null || Number.isNaN(v)) return '0%';
  return `${(v * 100).toFixed(digits)}%`;
}

/** Convert H&M anonymized relative price (~0.005–0.08) to an illustrative MXN tag or clean index. */
export function formatHmPrice(raw?: number | null): string | null {
  if (raw === undefined || raw === null || raw <= 0) return null;
  // H&M Kaggle price is scaled roughly so 0.01693 ~ 19.99 EUR (~$399 MXN)
  const mxn = Math.max(99, Math.round((raw * 23500) / 10) * 10 - 1);
  return `$${formatInt(mxn)} MXN`;
}
