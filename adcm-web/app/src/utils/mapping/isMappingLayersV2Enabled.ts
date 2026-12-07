export const MAPPING_LAYERS_V2_STORAGE_KEY = 'adcm/mappingLayersV2';
export const MAPPING_LAYERS_V2_QUERY = 'mappingLayers';
export const MAPPING_LAYERS_V2_FORCE_TRUE_MIGRATION_KEY = 'adcm/mappingLayersV2.forceTrue';

type MappingLayersStorage = Pick<Storage, 'getItem' | 'setItem'>;

const readQueryFlag = (search: string): boolean | undefined => {
  const normalized = search.startsWith('?') ? search.slice(1) : search;
  if (!normalized) {
    return undefined;
  }

  const params = new URLSearchParams(normalized);
  const value = params.get(MAPPING_LAYERS_V2_QUERY);
  if (value === '1') {
    return true;
  }
  if (value === '0') {
    return false;
  }

  return undefined;
};

const readStorageFlag = (storage: Pick<Storage, 'getItem'>): boolean | undefined => {
  const value = storage.getItem(MAPPING_LAYERS_V2_STORAGE_KEY);
  if (value === 'true') {
    console.info('modern mapping');
    return true;
  }
  if (value === 'false') {
    console.info('legacy mapping');
    return false;
  }

  return undefined;
};

const migrateStorageToDefaultTrue = (storage: MappingLayersStorage) => {
  if (storage.getItem(MAPPING_LAYERS_V2_FORCE_TRUE_MIGRATION_KEY) === '1') {
    return;
  }

  storage.setItem(MAPPING_LAYERS_V2_STORAGE_KEY, 'true');
  storage.setItem(MAPPING_LAYERS_V2_FORCE_TRUE_MIGRATION_KEY, '1');
};

export const isMappingLayersV2Enabled = (
  search: string = typeof window !== 'undefined' ? window.location.search : '',
  storage: MappingLayersStorage | undefined = typeof localStorage !== 'undefined' ? localStorage : undefined,
): boolean => {
  const fromQuery = readQueryFlag(search);
  if (fromQuery !== undefined) {
    return fromQuery;
  }

  if (storage) {
    migrateStorageToDefaultTrue(storage);
    const fromStorage = readStorageFlag(storage);
    if (fromStorage !== undefined) {
      return fromStorage;
    }
  }

  return true;
};
