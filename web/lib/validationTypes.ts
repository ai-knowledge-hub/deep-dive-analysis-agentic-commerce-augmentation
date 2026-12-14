/** Experiment evidence summary; synthetic history never grants observed-evidence authority. */
export type ValidationSummary = {
  synthetic_jobs_completed?: number;
  total_logged: number;
  observed_signals_logged?: number;
  verified_runs: number;
  observed_runs_verified?: number;
  correct_runs: number;
  observed_correct_runs?: number;
  accuracy: number;
  observed_accuracy?: number;
  unlock_ready: boolean;
  observed_unlock_ready?: boolean;
  progress: number;
  observed_progress?: number;
  accuracy_target: number;
  target_accuracy?: number;
};
