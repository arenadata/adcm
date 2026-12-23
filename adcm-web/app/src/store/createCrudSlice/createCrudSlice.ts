import type { ModalState } from '@models/modal';
import type {
  ActionReducerMapBuilder,
  Draft,
  PayloadAction,
  SliceCaseReducers,
  SliceSelectors,
  ValidateSliceCaseReducers,
} from '@reduxjs/toolkit';
import { createSlice } from '@reduxjs/toolkit';

type ExtractEntity<S> = S extends ModalState<infer E, string> ? E : never;

interface CreateCrudSliceOptions<
  EntityName extends string,
  S extends ModalState<ExtractEntity<S>, EntityName>,
  CR extends SliceCaseReducers<S>,
  Name extends string = string,
> {
  name: Name;
  entityName: EntityName;
  createInitialState: () => S;
  reducers: ValidateSliceCaseReducers<S, CR>;
  extraReducers?: (builder: ActionReducerMapBuilder<S>) => void;
}

export function createCrudSlice<
  EntityName extends string,
  S extends ModalState<ExtractEntity<S>, string>,
  CR extends SliceCaseReducers<S>,
>(options: CreateCrudSliceOptions<EntityName, S, CR>) {
  const { name, entityName, createInitialState, reducers, extraReducers } = options;

  const crudReducers = {
    setIsActionInProgress(state: Draft<S>, action: PayloadAction<boolean>) {
      state.isActionInProgress = action.payload;
    },
    openCreateDialog(state: Draft<S>) {
      state.createDialog.isOpen = true;
    },
    openUpdateDialog(state: Draft<S>, action: PayloadAction<ExtractEntity<S>>) {
      state.updateDialog[entityName] = action.payload;
    },
    openDeleteDialog(state: Draft<S>, action: PayloadAction<ExtractEntity<S>>) {
      state.deleteDialog[entityName] = action.payload;
    },
    closeCreateDialog(state: Draft<S>) {
      state.createDialog.isOpen = false;
    },
    closeUpdateDialog(state: Draft<S>) {
      state.updateDialog[entityName] = null;
    },
    closeDeleteDialog(state: Draft<S>) {
      state.deleteDialog[entityName] = null;
    },
    cleanupActions() {
      return createInitialState();
    },
  };

  // RTK 2 cannot infer reducer types through the spread, so pass them explicitly
  return createSlice<S, CR & typeof crudReducers, string, SliceSelectors<S>>({
    name,
    initialState: createInitialState,
    reducers: { ...reducers, ...crudReducers },
    extraReducers,
  });
}
