module TrionMathValidation

export empirical_coverage,
       entropy_budget,
       normalized_shannon_entropy,
       predictive_distribution,
       validate_prediction_interval

function finite_nonnegative(value::Real, name::AbstractString)::Float64
    value isa Bool && throw(ArgumentError("$name must be a finite non-negative number."))
    result = Float64(value)
    isfinite(result) && result >= 0 || throw(ArgumentError("$name must be a finite non-negative number."))
    return result
end

"""
    entropy_budget(information_gained, entropy_cost, threshold)

Evaluate the source's L0.5 strict selection ratio. A zero-cost signal has no finite
ratio; matching the backend's explicit convention, it is selected only when gain
is positive. This arithmetic does not claim that the measures have been calibrated.
"""
function entropy_budget(information_gained::Real, entropy_cost::Real, threshold::Real)
    gained = finite_nonnegative(information_gained, "information_gained")
    cost = finite_nonnegative(entropy_cost, "entropy_cost")
    limit = finite_nonnegative(threshold, "threshold")
    ratio = cost == 0 ? nothing : gained / cost
    selected = gained > 0 && (ratio === nothing || ratio > limit)
    return (ratio=ratio, threshold=limit, selected=selected, zero_entropy_cost=(cost == 0))
end

"""
    normalized_shannon_entropy(values)

Compute the base-2 Shannon entropy of non-negative counts, normalized by log2(N).
Positive rescaling leaves the distribution and result unchanged. Values must be
finite; empty, singleton, and all-zero inputs return zero as the Python operation does.
"""
function normalized_shannon_entropy(values::AbstractVector{<:Real})::Float64
    counts = Float64[]
    for (index, value) in enumerate(values)
        push!(counts, finite_nonnegative(value, "entropy value $index"))
    end
    length(counts) <= 1 && return 0.0

    maximum_count = maximum(counts; init=0.0)
    maximum_count == 0 && return 0.0
    scaled = counts ./ maximum_count
    total = sum(scaled)
    probabilities = (value / total for value in scaled if value > 0)
    entropy = -sum(probability * log2(probability) for probability in probabilities)
    result = entropy / log2(length(counts))
    return clamp(result, 0.0, 1.0)
end

"""Validate finite ordered bounds and, when supplied, a point within the interval."""
function validate_prediction_interval(interval::AbstractVector{<:Real}; point::Union{Nothing,Real}=nothing)
    length(interval) == 2 || throw(ArgumentError("A prediction interval requires exactly two bounds."))
    lower = Float64(interval[1])
    upper = Float64(interval[2])
    isfinite(lower) && isfinite(upper) || throw(ArgumentError("Prediction interval bounds must be finite."))
    lower <= upper || throw(ArgumentError("Prediction interval bounds must be ascending."))
    if point !== nothing
        center = Float64(point)
        isfinite(center) || throw(ArgumentError("The prediction value must be finite."))
        lower <= center <= upper || throw(ArgumentError("The prediction value must lie within its reported interval."))
    end
    return (lower=lower, upper=upper, width=upper - lower, point=point === nothing ? nothing : Float64(point), ordered=true)
end

"""Compute empirical inclusive coverage; report a diagnostic, not a calibration proof."""
function empirical_coverage(interval::AbstractVector{<:Real}, outcomes::AbstractVector{<:Real})
    validated = validate_prediction_interval(interval)
    isempty(outcomes) && throw(ArgumentError("At least one realized outcome is required."))
    values = Float64[]
    for (index, value) in enumerate(outcomes)
        isfinite(Float64(value)) || throw(ArgumentError("Outcome $index must be finite."))
        push!(values, Float64(value))
    end
    covered = count(value -> validated.lower <= value <= validated.upper, values)
    total = length(values)
    coverage = covered / total
    standard_error = sqrt(coverage * (1 - coverage) / total)
    return (covered=covered, total=total, coverage=coverage, standard_error=standard_error, calibration_proven=false)
end

"""Recompute weighted mean, population deviation, and discrete inverse-CDF interval."""
function predictive_distribution(probabilities::AbstractVector{<:Real}, outcomes::AbstractVector{<:Real};
                                 lower_quantile::Real=0.025, upper_quantile::Real=0.975)
    length(probabilities) == length(outcomes) || throw(ArgumentError("Every outcome requires one probability."))
    isempty(probabilities) && throw(ArgumentError("At least one probability outcome is required."))
    lower_q = finite_nonnegative(lower_quantile, "lower_quantile")
    upper_q = finite_nonnegative(upper_quantile, "upper_quantile")
    lower_q <= upper_q <= 1 || throw(ArgumentError("Quantiles must be ascending values in [0, 1]."))

    raw_weights = Float64[]
    values = Float64[]
    for index in eachindex(probabilities, outcomes)
        push!(raw_weights, finite_nonnegative(probabilities[index], "probability $index"))
        isfinite(Float64(outcomes[index])) || throw(ArgumentError("Outcome $index must be finite."))
        push!(values, Float64(outcomes[index]))
    end
    weight_total = sum(raw_weights)
    isfinite(weight_total) && weight_total > 0 || throw(ArgumentError("Probabilities must have a finite positive sum."))
    weights = raw_weights ./ weight_total
    mean = sum(weights .* values)
    variance = sum(weights .* ((values .- mean) .^ 2))
    order = sortperm(values)
    sorted_values = values[order]
    sorted_weights = weights[order]

    function quantile(probability::Float64)::Float64
        cumulative = 0.0
        for index in eachindex(sorted_values)
            cumulative += sorted_weights[index]
            if cumulative + 1e-15 >= probability
                return sorted_values[index]
            end
        end
        return sorted_values[end]
    end

    interval = [quantile(lower_q), quantile(upper_q)]
    return (mean=mean, std_dev=sqrt(max(0.0, variance)), ci95=interval,
            normalized_probabilities=weights, empirical_calibration=false)
end

end # module
