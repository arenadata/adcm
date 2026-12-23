import type {
  AsyncThunkPayloadCreator,
  SliceCaseReducers,
  ValidateSliceCaseReducers,
  PayloadAction,
  ActionReducerMapBuilder,
  Draft,
  SliceSelectors,
} from '@reduxjs/toolkit';
import {
  createSlice,
  // eslint-disable-next-line @typescript-eslint/no-restricted-imports
  createAsyncThunk as createReduxAsyncThunk,
} from '@reduxjs/toolkit';
import type { AppStore, AppDispatch } from './store';
import type { ListState, PaginationParams, SortParams } from '@models/table';

type ThunkApiConfig = { state: AppStore; dispatch: AppDispatch };

export function createAsyncThunk<Returned, ThunkArg = void>(
  typePrefix: string,
  payloadCreator: AsyncThunkPayloadCreator<Returned, ThunkArg, ThunkApiConfig>,
) {
  return createReduxAsyncThunk<Returned, ThunkArg>(typePrefix, payloadCreator);
}

type ExtractFilter<S> = S extends ListState<infer F, infer _E> ? F : never;

type ExtractEntity<S> = S extends ListState<infer _F, infer E> ? E : never;

type ExtractSortParams<S> = SortParams<ExtractEntity<S>>;

interface CreateListSliceOptions<
  S extends ListState<ExtractFilter<S>, ExtractEntity<S>>,
  CR extends SliceCaseReducers<S>,
  Name extends string = string,
> {
  name: Name;
  createInitialState: () => S;
  reducers: ValidateSliceCaseReducers<S, CR>;
  extraReducers?: (builder: ActionReducerMapBuilder<S>) => void;
}

export function createListSlice<
  S extends ListState<ExtractFilter<S>, ExtractEntity<S>>,
  CR extends SliceCaseReducers<S>,
>(options: CreateListSliceOptions<S, CR>) {
  const { name, createInitialState, reducers, extraReducers } = options;

  const listReducers = {
    setFilter(state: Draft<S>, action: PayloadAction<Partial<ExtractFilter<S>>>) {
      state.filter = {
        ...state.filter,
        ...action.payload,
      };
      state.paginationParams.pageNumber = 0;
    },
    resetFilter(state: Draft<S>) {
      const initialData = createInitialState();
      state.filter = initialData.filter as Draft<S>['filter'];
    },
    setPaginationParams(state: Draft<S>, action: PayloadAction<PaginationParams>) {
      state.paginationParams = action.payload;
    },
    setSortParams(state: Draft<S>, action: PayloadAction<ExtractSortParams<S>>) {
      state.sortParams = action.payload as Draft<S>['sortParams'];
    },
    resetSortParams(state: Draft<S>) {
      state.sortParams = createInitialState().sortParams as Draft<S>['sortParams'];
    },
    setRequestFrequency(state: Draft<S>, action: PayloadAction<number>) {
      state.requestFrequency = action.payload;
    },
    cleanupList() {
      return createInitialState();
    },
  };

  // RTK 2 cannot infer reducer types through the spread, so pass them explicitly
  return createSlice<S, CR & typeof listReducers, string, SliceSelectors<S>>({
    name,
    initialState: createInitialState(),
    reducers: { ...reducers, ...listReducers },
    extraReducers,
  });
}
