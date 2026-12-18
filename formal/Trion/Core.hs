-- | Pure Haskell models of TRION core arithmetic.
-- Not compiled or machine-checked on this machine (no GHC installed).
module Trion.Core
  ( bounded
  , informationConservation
  , signalSelected
  , evolutionaryFitness
  , genesisConfidence
  , shannonEntropy
  , diversityWeight
  , diversityWeightedBft
  , slashRate
  , disputeArithmetic
  ) where

-- | Clamp to [0, 1]; NaN maps to 0 for total, explicit behaviour.
bounded :: Double -> Double
bounded x
  | isNaN x = 0
  | x < 0 = 0
  | x > 1 = 1
  | otherwise = x

-- | L0.4 arithmetic: total = previous + consumed - transformed.
-- The implementation checks non-negative inputs before this model is called.
informationConservation :: Double -> Double -> Double -> Double
informationConservation previous consumed transformed =
  previous + consumed - transformed

-- | L0.5 selection: gain / cost > threshold, or zero cost with positive gain.
signalSelected :: Double -> Double -> Double -> Bool
signalSelected gained cost threshold
  | gained <= 0 = False
  | cost == 0 = True
  | otherwise = gained / cost > threshold

-- | L0.6 fitness: PA * ICE * AS * Love. Love = 0 forces 0.
evolutionaryFitness :: Double -> Double -> Double -> Double -> Double
evolutionaryFitness pa ice asC love =
  bounded pa * bounded ice * bounded asC * bounded love

-- | L2.3 genesis confidence: 1 - exp(-lambda * depth).
-- The Python implementation returns the bounded expression; see protocol.py
-- for the authoritative formula used by the app.
genesisConfidence :: Double -> Double -> Double
genesisConfidence depth lam = bounded (1 - exp (-lam * depth))

-- | L1.1 normalized Shannon entropy of non-negative weights.
shannonEntropy :: [Double] -> Maybe Double
shannonEntropy values
  | null values = Nothing
  | any (\v -> isNaN v || isInfinite v || v < 0) values = Nothing
  | total <= 0 = Just 0
  | otherwise = Just (-(sum [p * logBase 2 p | p <- probs, p > 0]))
  where
    total = sum values
    probs = map (/ total) values

-- | L4.1 diversity factor d_j = 1 - corr_j for corr in [-1, 1].
diversityWeight :: Double -> Maybe Double
diversityWeight corr
  | isNaN corr || corr < (-1) || corr > 1 = Nothing
  | otherwise = Just (1 - corr)

-- | L4.1-4.2 weighted in-window stake share. Correlations outside [-1,1]
-- produce Nothing; empty input produces Nothing.
diversityWeightedBft
  :: [Double] -> [Double] -> [Double] -> Double -> Double -> Double -> Maybe Double
diversityWeightedBft predictions shares correlations reference deltaBase volatility
  | not (length predictions == length shares && length shares == length correlations) = Nothing
  | null predictions = Nothing
  | otherwise = do
      diversities <- mapM diversityWeight correlations
      let window = max 0 deltaBase * (1 + bounded volatility)
          weights =
            [ max 0 share * d
            | (share, d) <- zip shares diversities
            ]
          total = sum weights
          agreed =
            sum
              [ weight
              | (value, weight) <- zip predictions weights
              , abs (value - reference) <= window
              ]
      if total <= 0 then Nothing else Just (agreed / total)

-- | L4.9 slash rate in basis points (out of 10,000).
slashRate :: String -> Double -> Double -> Double
slashRate condition belowDays uptimeShortfall =
  case condition of
    "COORDINATED_ATTACK_CONFIRMED" -> 0.50
    "SUSTAINED_LOW_ACCURACY" -> min 1 (0.03 * fromIntegral (ceiling (belowDays / 30)))
    "HARDWARE_SECURITY_FAILURE" -> 0.10
    "UPTIME_FAILURE" -> min 1 (0.001 * uptimeShortfall)
    "SYBIL_CLUSTER_CONFIRMED" -> 0.25
    _ -> 0

-- | L4.9 dispute arithmetic: upheld returns the bond and reverses the slash.
disputeArithmetic :: Double -> Double -> Bool -> (Double, Double, Double)
disputeArithmetic slash bond upheld
  | upheld = (0, bond, 0)
  | otherwise = (slash, 0, bond)
