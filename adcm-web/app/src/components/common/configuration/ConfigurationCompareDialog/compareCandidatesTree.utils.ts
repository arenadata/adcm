import type { AdcmConfigCompareCandidate, AdcmConfigShortView, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateId } from '@models/adcm';
import type { Node } from '@uikit/CollapseTree2/CollapseNode.types';
import { dateToString } from '@utils/date/dateConvertUtils';
import { COMPARE_DRAFT_LABEL } from './ConfigurationCompareDialog.constants';

export type CompareTreeNodeKind = 'folder' | 'config';

export type CompareTreeNodeData = {
  kind: CompareTreeNodeKind;
  title: string;
  candidateId?: number;
  config?: AdcmConfigShortView;
};

export type CompareTreeNode = Node<CompareTreeNodeData>;

type FolderBucket = {
  key: string;
  title: string;
  childrenFolders: Map<string, FolderBucket>;
  configs: { candidateId: number; config: AdcmConfigShortView }[];
};

const ensureFolder = (map: Map<string, FolderBucket>, key: string, title: string): FolderBucket => {
  const existing = map.get(key);
  if (existing) return existing;

  const folder: FolderBucket = { key, title, childrenFolders: new Map(), configs: [] };
  map.set(key, folder);
  return folder;
};

const folderToNodes = (folders: Map<string, FolderBucket>): CompareTreeNode[] =>
  Array.from(folders.values()).map(
    (folder, index): CompareTreeNode => ({
      key: folder.key,
      index,
      data: { kind: 'folder', title: folder.title },
      children: [
        ...folderToNodes(folder.childrenFolders),
        ...folder.configs.map(
          (item, configIndex): CompareTreeNode => ({
            key: `config-${item.candidateId}-${item.config.id}`,
            index: configIndex,
            data: {
              kind: 'config',
              title: '',
              candidateId: item.candidateId,
              config: item.config,
            },
          }),
        ),
      ],
    }),
  );

const DRAFT_CONFIG: AdcmConfigShortView = {
  id: 0,
  creationTime: '',
  description: 'Draft Configuration',
  createdBy: '',
  isCurrent: false,
};

export const buildCompareCandidatesTree = (
  candidates: AdcmConfigCompareCandidate[],
  options?: { includeDraft?: boolean; draftCandidateId?: number },
): CompareTreeNode => {
  const rootFolders = new Map<string, FolderBucket>();

  for (const candidate of candidates) {
    if (!candidate.objects.length) continue;

    let currentMap = rootFolders;
    let currentFolder: FolderBucket | null = null;
    const candidateId = getCompareCandidateId(candidate);

    for (const object of candidate.objects) {
      currentFolder = ensureFolder(currentMap, `${object.type}-${object.id}`, object.name);
      currentMap = currentFolder.childrenFolders;
    }

    if (!currentFolder) continue;

    if (options?.includeDraft && options.draftCandidateId === candidateId) {
      currentFolder.configs.push({ candidateId, config: DRAFT_CONFIG });
    }

    for (const cfg of candidate.configs) {
      currentFolder.configs.push({ candidateId, config: cfg });
    }
  }

  return {
    key: 'compare-root',
    index: 0,
    data: { kind: 'folder', title: 'root' },
    children: folderToNodes(rootFolders),
  };
};

export const findConfigInCandidates = (
  candidates: AdcmConfigCompareCandidate[],
  configId: number,
  candidateId?: number,
): { candidate: AdcmConfigCompareCandidate; config: AdcmConfigShortView } | null => {
  for (const candidate of candidates) {
    if (candidateId !== undefined && getCompareCandidateId(candidate) !== candidateId) continue;
    const config = candidate.configs.find((item) => item.id === configId);
    if (config) return { candidate, config };
  }
  return null;
};

export const getCompareSelectionLabel = (
  candidates: AdcmConfigCompareCandidate[],
  selection: AdcmConfigCompareSelection | null,
): string => {
  if (!selection) return '';
  if (selection.configId === 0) return COMPARE_DRAFT_LABEL;

  const found = findConfigInCandidates(candidates, selection.configId, selection.candidateId);
  if (!found) return '';

  const { config } = found;
  const date = dateToString(new Date(config.creationTime), { toUtc: true });
  return `${date} - ${config.description || String(config.id)}`;
};
