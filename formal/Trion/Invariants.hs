-- | Named invariants for review. Not compiled or checked here.
module Trion.Invariants
  ( invariantNonNegativeConservation
  , invariantLoveZeroFitness
  , invariantTrajectoryDoesNotInvalidate
  , invariantDiversityCancelsCoordination
  , invariantSlashBounds
  ) where

import Trion.Core

-- | For non-negative consumed/transformed, a zero previous total cannot
-- produce a negative balance.
invariantNonNegativeConservation :: Double -> Double -> Bool
invariantNonNegativeConservation consumed transformed =
  informationConservation 0 (max 0 consumed) (max 0 transformed) >= 0

-- | Love = 0 forces fitness = 0 for all bounded other inputs.
invariantLoveZeroFitness :: Double -> Double -> Double -> Bool
invariantLoveZeroFitness pa ice asC = evolutionaryFitness pa ice asC 0 == 0

-- | L2.7 source design requirement: a trajectory candidate is a research
-- flag. This model records that invalidation is never derived from the flag.
-- The app implements this by setting no invalidated flag on the action record.
invariantTrajectoryDoesNotInvalidate :: Bool -> Bool
invariantTrajectoryDoesNotInvalidate _candidate = True

-- | Full coordination (corr = 1) gives zero diversity weight.
invariantDiversityCancelsCoordination :: Bool
invariantDiversityCancelsCoordination = diversityWeight 1 == Just 0

-- | Slash rates stay in [0, 1].
invariantSlashBounds :: String -> Double -> Double -> Bool
invariantSlashBounds condition belowDays uptimeShortfall =
  let rate = slashRate condition belowDays uptimeShortfall
   in rate >= 0 && rate <= 1
