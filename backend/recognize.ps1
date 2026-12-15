$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Text.UTF8Encoding]::new()
[Console]::OutputEncoding = [Text.UTF8Encoding]::new()
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
public class TextLine {
    public static float[] Pixels(byte[] gray, int padded) {
        var plane = padded * 48;
        var width = gray.Length / 48;
        var data = new float[3 * plane];
        for (int i=0; i<gray.Length; i++) {
            int j = (i / width) * padded + i % width;
            data[j] = data[j+plane] = data[j+2*plane] = gray[i]/127.5f-1;
        }
        return data;
    }
    public static int[] Decode(object vector, object shape, out float confidence) {
        var scores = System.Linq.Enumerable.ToArray((IReadOnlyList<float>)vector);
        int classes = (int)((IReadOnlyList<long>)shape)[2];
        var result = new List<int>();
        int last = -1;
        confidence = 1;
        for (int i=0; i<scores.Length; i+=classes) {
            int best = 0;
            for(int j=1; j<classes; j++)
                if(scores[i+j] > scores[i+best]) best=j;
            if(best!=0 && best!=last) {
                result.Add(best);
                confidence=Math.Min(confidence,scores[i+best]);
            }
            last=best;
        }
        return result.ToArray();
    }
}
'@
$model = [Windows.AI.MachineLearning.LearningModel,Windows.AI.MachineLearning,ContentType=WindowsRuntime]::LoadFromFilePath(
    (Join-Path $PSScriptRoot 'models/ch_PP-OCRv4_rec_infer.onnx'))
$session = [Windows.AI.MachineLearning.LearningModelSession,Windows.AI.MachineLearning,ContentType=WindowsRuntime]::new($model)
foreach ($line in (ConvertFrom-Json -InputObject ([Console]::In.ReadToEnd()))) {
    $gray = [Convert]::FromBase64String($line)
    $width = [Math]::Max(320,[int]($gray.Length/48))
    $tensor = [Windows.AI.MachineLearning.TensorFloat,Windows.AI.MachineLearning,ContentType=WindowsRuntime]::CreateFromArray(
        [long[]]@(1,3,48,$width), [TextLine]::Pixels($gray,$width))
    $binding = [Windows.AI.MachineLearning.LearningModelBinding,Windows.AI.MachineLearning,ContentType=WindowsRuntime]::new($session)
    $binding.Bind($model.InputFeatures[0].Name,$tensor)
    $result = $session.Evaluate($binding,'ocr')
    $output = ($result.Outputs | Select-Object -First 1).Value
    $confidence = [float]0
    $ids = [TextLine]::Decode($output.GetAsVectorView(),$output.Shape,[ref]$confidence)
    [Console]::WriteLine((ConvertTo-Json -Compress @{ids=$ids;confidence=$confidence}))
}





